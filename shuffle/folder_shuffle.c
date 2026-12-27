/*
 * Whole-card shuffle for folder view (mengine.ap, bank 0x7b26a000).
 *
 * Every song change moves to the next folder of a random folder order. Round r plays song
 * number r of each folder's own random order, so no song repeats until its folder runs out.
 * Both orders are keyed permutations: nothing is stored per folder or per song, and the
 * previous song is found by computing the order backwards.
 *
 * The keyed permutation and the folder walk are adapted from the MECHEN M30 firmware project
 * (MIT, see LICENSE.mechen-m30).
 */
#include "firmware.h"

#define NOINLINE    static __attribute__((noinline))
#define MAX_LAYER   8               /* same depth limit as the stock walker */
#define NO_MARK     0xffff          /* what fsel_init leaves in MARK */

NOINLINE u32 mix(u32 x)
{
    x ^= x >> 16;
    x *= 0x7feb352du;
    x ^= x >> 15;
    x *= 0x846ca68bu;
    x ^= x >> 16;
    return x;
}

/* Position of item x (0 <= x < n) in the order selected by tweak. n <= 65536. */
NOINLINE u32 permute(u32 x, u32 n, u32 tweak)
{
    u32 half = 1, mask;
    int k;

    while ((1u << (2 * half)) < n)
        half++;
    mask = (1u << half) - 1;
    do {
        u32 l = x >> half, r = x & mask;

        for (k = 0; k < 4; k++) {
            u32 t = l ^ (mix((r | (u32)STATE->key[k] << 16) ^ tweak) & mask);
            l = r;
            r = t;
        }
        x = l << half | r;
    } while (x >= n);
    return x;
}

/* Never NO_MARK. */
NOINLINE u16 checksum(void)
{
    volatile u16 *p = (volatile u16 *)STATE;
    u32 h = 1;
    int i;

    for (i = 0; i < STATE_WORDS; i++)
        h = mix(h + p[i]);
    return h & 0x7fff;
}

NOINLINE u16 count_songs(void)
{
    u16 n = 0;
    u8 op = DIR_HEAD;

    while (n < 0xffff && VFS_FIND(op, SONG_TYPES)) {
        n++;
        op = DIR_NEXT;
    }
    return n;
}

/* Depth-first step to the next folder: 1 moved, 0 no more folders, -1 error. */
NOINLINE int next_folder(void)
{
    u8 op = DIR_HEAD;

    for (;;) {
        if (LAYER < MAX_LAYER && VFS_FIND(op, FOLDERS)) {
            if (!VFS_CD(CD_SUB))
                return -1;
            LAYER++;
            return 1;
        }
        if (LAYER == 0)
            return 0;
        if (!VFS_CD(CD_BACK))
            return -1;
        LAYER--;
        op = DIR_NEXT;
    }
}

/*
 * Walk the card from the root, counting folders that hold songs. target 0 returns the count.
 * Otherwise stop inside folder number target (from 1) and return target. 0 means failure.
 */
NOINLINE u32 walk(u32 target)
{
    u32 n = 0;
    int moved;

    GO_ROOT();
    do {
        if (VFS_FIND(DIR_HEAD, SONG_TYPES) && ++n == target)
            return n;
        moved = next_folder();
    } while (moved > 0);
    return target || moved ? 0 : n;
}

/* Recount after fsel_init (new card or list). An unchanged card keeps its order. */
NOINLINE int prepare(void)
{
    volatile struct state *s = STATE;
    u32 n, h;
    int i, valid = s->sum == checksum();

    if (valid && MARK == s->sum)
        return 1;
    n = walk(0);
    if (n == 0)
        return 0;
    if (n > 0xffff)
        n = 0xffff;
    if (!valid || s->folders != n) {
        h = CLOCK() ^ n;
        for (i = 0; i < 4; i++) {
            h = mix(h + RANDOM());
            s->key[i] = (u16)h;
        }
        s->folders = n;
        s->pos = 0;
        s->round = 0;
        s->sum = checksum();
    }
    return 1;
}

NOINLINE u32 play(void *out, int back, select_fn stock)
{
    volatile struct state *s = STATE;
    int tries;

    if (SHUFFLE != 1)
        return stock(out);
    for (tries = 0; tries < 2 && prepare(); tries++) {
        u32 n = s->folders, pos = s->pos, round = s->round, folder, songs;

        /* pos is one past the folder being played. Going back stops at the first song. */
        if (!back) {
            if (pos++ >= n) {
                pos = 1;
                round = (u16)(round + 1);
            }
        } else if (pos > 1) {
            pos--;
        } else if (round > 0) {
            round--;
            pos = n;
        } else {
            pos = 1;
        }
        /* Saved first, so a folder that cannot be read is skipped on the next try. */
        s->pos = pos;
        s->round = round;
        s->sum = checksum();
        folder = permute(pos - 1, n, mix(round)) + 1;
        if (walk(folder) == folder && (songs = count_songs()) != 0) {
            FILE_TOTAL = songs;
            FILE_NO = 0;
            MARK = s->sum;
            FSEL_ERROR = 0;
            return SELECT_SONG(out, permute(round % songs, songs, (round / songs + 1) << 16 | folder) + 1);
        }
        MARK = NO_MARK;             /* card changed or unreadable folder: recount */
    }
    GO_ROOT();
    return stock(out);
}

u32 next_song(void *out)
{
    return play(out, 0, STOCK_NEXT);
}

u32 prev_song(void *out)
{
    return play(out, 1, STOCK_PREV);
}
