/*
 * Runs shuffle/folder_shuffle.c on a fake card.
 * stdin: the card, 's' = song, '(' ... ')' = folder, 'X' ... ')' = folder that cannot be opened.
 * argv: random seed, then commands: nN = N times next, pN = N times previous, i = fsel_init,
 * o = shuffle off, dN = delete the N-th song.
 * With -DCHIP it runs the compiled bank of the patched mengine.ap instead, see chip_firmware.h.
 * Prints one "song folder" line per song change, "stock-next"/"stock-prev" when the stock code
 * is called, and at the end "reads R" = directory entries read.
 */
#include <stdio.h>
#include <stdlib.h>
#ifdef CHIP
#include "chip_firmware.h"
#else
#include "../shuffle/folder_shuffle.c"
#endif

struct node { char kind; int first, next, parent, id; };
static struct node *t;
static int cur_dir, cursor = -1;
static unsigned long reads;
static u32 seed;

#ifndef CHIP
volatile struct state test_state;
volatile u8 FSEL_ERROR, LAYER, SHUFFLE;
volatile u16 FILE_NO, FILE_TOTAL, MARK;
#endif

static void die(const char *why) { printf("harness: %s\n", why); exit(1); }

u32 test_random(void) { return (seed = seed * 1103515245u + 12345u) >> 16; }

u32 test_find(int op, u32 type)
{
    int i;

    if (op == DIR_NEXT && cursor < 0)
        die("DIR_NEXT without a position");
    for (i = op == DIR_HEAD ? t[cur_dir].first : t[cursor].next; i; i = t[i].next) {
        reads++;
        if (type == FOLDERS ? t[i].kind == '(' || t[i].kind == 'X' : t[i].kind == 's') {
            cursor = i;
            return 1;
        }
    }
    return 0;
}

int test_cd(int where)
{
    if (where == CD_SUB) {
        if (cursor < 0 || t[cursor].kind == 's')
            die("cd into something that is not a folder");
        if (t[cursor].kind == 'X')
            return 0;
        cur_dir = cursor;
        cursor = -1;
    } else {
        if (cur_dir == 0)
            die("cd above the root");
        cursor = cur_dir;
        cur_dir = t[cur_dir].parent;
    }
    return 1;
}

void test_root(void)
{
    cur_dir = 0;
    cursor = -1;
    LAYER = 0;
    FILE_NO = FILE_TOTAL = 0;
    MARK = NO_MARK;
}

u32 test_select(void *out, u16 n)
{
    int op = DIR_HEAD, i;

    if (n == 0 || n > FILE_TOTAL || FILE_NO != 0)
        die("bad song number");
    for (i = 0; i < n; i++, op = DIR_NEXT)
        if (!test_find(op, SONG_TYPES))
            die("song not found");
    FILE_NO = n;
    printf("%d %d\n", t[cursor].id, cur_dir);
    return 1;
}

u32 test_stock_next(void *out) { puts("stock-next"); return 1; }
u32 test_stock_prev(void *out) { puts("stock-prev"); return 1; }

int main(int argc, char **argv)
{
    int c, n = 0, cap = 1 << 17, dir = 0, songs = 0, a, *last = calloc(cap, sizeof *last);

#ifdef CHIP
    load_chip();
#endif
    *STATE = (struct state){{0xdead, 0xbeef, 1, 2}, 3, 4, 5, 6};    /* garbage at power on */
    SHUFFLE = 1;
    MARK = NO_MARK;
    t = calloc(cap, sizeof *t);
    while ((c = getchar()) != EOF && c != '\n') {
        if (c == ')') {
            dir = t[dir].parent;
            continue;
        }
        if (++n >= cap)
            die("card too big");
        t[n].kind = c;
        t[n].parent = dir;
        if (last[dir]) t[last[dir]].next = n; else t[dir].first = n;
        last[dir] = n;
        if (c == 's') t[n].id = ++songs; else dir = n;
    }
    seed = strtoul(argv[1], 0, 0);
    for (a = 2; a < argc; a++) {
        long k = strtol(argv[a] + 1, 0, 0);

        switch (argv[a][0]) {
        case 'n': while (k--) next_song(0); break;
        case 'p': while (k--) prev_song(0); break;
        case 'i': test_root(); break;
        case 'o': SHUFFLE = 0; break;
        case 'd': for (c = 1; c <= n; c++) if (t[c].id == k) t[c].kind = '-'; break;
        }
    }
    printf("reads %lu\n", reads);
    return 0;
}
