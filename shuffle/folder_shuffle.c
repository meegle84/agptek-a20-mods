/*
 * Whole-card shuffle for folder view (mengine.ap, bank 0x7b26a000).
 *
 * Every song change moves to the next folder of a random folder order. Round r plays song
 * number r of each folder's own random order, so no song repeats until its folder runs out.
 * Both orders are keyed permutations, and the previous song is found by computing the order
 * backwards.
 *
 * SHUFFLE.IDX, in the root of the card, holds the place of every folder with songs, so a song
 * change does not walk the card. It is written on the first shuffle and again when a place no
 * longer holds the folder it was made for. Without a usable index every song change walks.
 *
 * The keyed permutation and the folder walk are adapted from the MECHEN M30 firmware project
 * (MIT, see LICENSE.mechen-m30).
 */
#include "firmware.h"

#define NOINLINE    static __attribute__((noinline))
#define MAX_LAYER   8               /* same depth limit as the stock walker */
#define NO_MARK     0xffff          /* what fsel_init leaves in MARK */
#define MAGIC       0x31584449u     /* "IDX1", start of the checksums */
#define MAX_INDEX   16380u          /* folders the file has room for */
#define FILE_SIZE   ((1 + MAX_INDEX / PER_SECTOR) * SECTOR)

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

NOINLINE u32 hash(volatile void *words, int n)
{
    volatile u32 *w = words;
    u32 h = MAGIC;

    while (n--)
        h = mix(h + *w++);
    return h;
}

/* Never NO_MARK. */
NOINLINE u16 checksum(void)
{
    return hash(STATE, STATE_WORDS) & 0x7fff;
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

NOINLINE void clear_sector(void)
{
    volatile u32 *w = (volatile u32 *)IO;
    int i;

    for (i = 0; i < SECTOR / 4; i++)
        w[i] = 0;
}

NOINLINE void write_sector(u32 file, u32 build)
{
    IO->build = build;
    IO->sum = hash(IO, SECTOR / 4 - 1);
    VFS_WRITE(IO, file);
}

/* Build number of the sector, 0 if it is damaged. */
NOINLINE u32 read_sector(u32 file)
{
    clear_sector();
    VFS_READ(IO, file);
    return IO->sum == hash(IO, SECTOR / 4 - 1) ? IO->build : 0;
}

/* Leaves the root as the current folder. */
NOINLINE u32 open_index(u32 mode)
{
    GO_ROOT();
    /* Byte order mark and UTF-16 name, as numbers because the bank has no data. */
    IO->name[0] = 'S' << 16 | 0xfeff;
    IO->name[1] = 'U' << 16 | 'H';
    IO->name[2] = 'F' << 16 | 'F';
    IO->name[3] = 'E' << 16 | 'L';
    IO->name[4] = 'I' << 16 | '.';
    IO->name[5] = 'X' << 16 | 'D';
    IO->name[6] = 0;
    return VFS_OPEN(IO->name, mode);
}

/* Build number of sector number n of the index, 0 if there is no such sector or no file. */
NOINLINE u32 load_sector(u32 n)
{
    u32 file = open_index(OPEN_READ), build;

    if (!file)
        return 0;
    VFS_SEEK(n * SECTOR, file);
    build = read_sector(file);
    VFS_CLOSE(file);
    return build;
}

/*
 * Walk the card from the root, counting folders that hold songs. target 0 returns the count.
 * Otherwise stop inside folder number target (from 1) and return target. 0 means failure.
 * With a file, write the place of every folder to it.
 */
NOINLINE u32 walk(u32 target, u32 file, u32 build)
{
    u32 n = 0, slot = 0;
    int moved;

    GO_ROOT();
    if (file)
        clear_sector();
    do {
        if (VFS_FIND(DIR_HEAD, SONG_TYPES)) {
            if (++n == target)
                return n;
            if (file && n <= MAX_INDEX) {
                struct record *r = &IO->record[slot];

                VFS_PLACE(r->path, r->entry, PLACE_GET);
                r->layer = LAYER;
                if (++slot == PER_SECTOR) {
                    write_sector(file, build);
                    VFS_PLACE(r->path, r->entry, PLACE_SET);
                    clear_sector();
                    slot = 0;
                }
            }
        }
        moved = next_folder();
    } while (moved > 0);
    if (slot)
        write_sector(file, build);
    return target || moved ? 0 : n;
}

/* Count the folders and write the index. *build is 0 if there is no usable index. */
NOINLINE u32 make_index(u32 *build)
{
    u32 id = (u16)(CLOCK() ^ RANDOM()) | 1, file = open_index(OPEN_MODIFY), n, i;

    if (!file) {
        /* The kernel cannot make a file longer later. */
        file = VFS_CREATE(IO->name, FILE_SIZE);
        if (file) {
            VFS_CLOSE(file);
            file = open_index(OPEN_MODIFY);
        }
    }
    if (file) {
        clear_sector();
        VFS_WRITE(IO, file);                            /* no header until the rest is right */
    }
    n = walk(0, file, id);
    if (!file)
        return n;
    VFS_CLOSE(file);
    if (n == 0 || n > MAX_INDEX || !(file = open_index(OPEN_MODIFY)))
        return n;
    VFS_SEEK(SECTOR, file);
    for (i = 0; i < n && read_sector(file) == id; i += PER_SECTOR)
        ;
    if (i >= n) {
        clear_sector();
        IO->folders = n;
        VFS_SEEK(0, file);
        write_sector(file, id);
        *build = id;
    }
    VFS_CLOSE(file);
    return n;
}

/* Enter folder number folder (from 1) through the index: 0 if it is not there any more. */
NOINLINE int jump(u32 folder)
{
    struct record *r = &IO->record[--folder % PER_SECTOR];

    if (load_sector(1 + folder / PER_SECTOR) != STATE->build
        || !(u8)VFS_PLACE(r->path, r->entry, PLACE_SET) || !VFS_FIND(DIR_HEAD, SONG_TYPES))
        return 0;
    LAYER = r->layer;
    VFS_PLACE(0, ENTRY, PLACE_GET);
    return ENTRY[0] == r->entry[0] && ENTRY[1] == r->entry[1];
}

/*
 * Count the folders after fsel_init (new card or list), from the index unless it is stale.
 * An unchanged card keeps its order.
 */
NOINLINE int prepare(int stale)
{
    volatile struct state *s = STATE;
    u32 n, h, build = 0;
    int i, valid = s->sum == checksum();

    if (!stale && valid && MARK == s->sum)
        return 1;
    if (!stale && (build = load_sector(0)) != 0)
        n = IO->folders;
    else
        n = make_index(&build);
    n = (u16)n;
    if (n == 0)
        return 0;
    if (!valid || s->folders != n) {
        h = CLOCK() ^ n;
        for (i = 0; i < 4; i++) {
            h = mix(h + RANDOM());
            s->key[i] = (u16)h;
        }
        s->folders = n;
        s->pos = 0;
        s->round = 0;
    }
    s->build = build;
    s->sum = checksum();
    return 1;
}

NOINLINE u32 play(void *out, int back, select_fn stock)
{
    volatile struct state *s = STATE;
    int tries;

    if (SHUFFLE != 1)
        return stock(out);
    /* A second try means that the card changed or a folder is unreadable. */
    for (tries = 0; tries < 2 && prepare(tries); tries++) {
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
        if ((s->build ? jump(folder) : walk(folder, 0, 0) == folder) && (songs = count_songs()) != 0) {
            FILE_TOTAL = songs;
            FILE_NO = 0;
            MARK = s->sum;
            FSEL_ERROR = 0;
            return SELECT_SONG(out, permute(round % songs, songs, (round / songs + 1) << 16 | folder) + 1);
        }
    }
    MARK = NO_MARK;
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
