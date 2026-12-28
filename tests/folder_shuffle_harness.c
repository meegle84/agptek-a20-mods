/*
 * Runs shuffle/folder_shuffle.c on a fake card.
 * stdin: the card, 's' = song, '(' ... ')' = folder, 'X' ... ')' = folder that cannot be opened.
 * argv: random seed, then commands: nN = N times next, pN = N times previous, i = fsel_init,
 * o = shuffle off, dN = delete the N-th song, DN = delete the folder of the N-th song,
 * z = power off and on, x = delete the index file.
 * Card faults: r = files cannot be created, wN = the next N writes work and later ones are lost,
 * cN = damage sector N of the index file, tN = cut the index file to N sectors.
 * With -DCHIP it runs the compiled bank of the patched mengine.ap instead, see chip_firmware.h.
 * Prints one "song folder" line per song change, "stock-next"/"stock-prev" when the stock code
 * is called, and at the end "reads R" = directory entries read
 * and "index W O" = sectors written to the index file and times it was opened.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef CHIP
#include "chip_firmware.h"
#else
#include "../shuffle/folder_shuffle.c"
#endif

struct node { char kind; int first, next, parent, id; };
#define CARD (1 << 17)
static struct node *t;
static int cur_dir, cursor = -1;
static unsigned long reads;
static u32 seed;

#ifndef CHIP
_Alignas(4) volatile struct state test_state;
struct sector test_io;
u32 test_entry[2];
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

/* A place is the open folder and the current entry, spread over the bytes the player uses. */
u32 test_place(void *path, void *entry, int op)
{
    u32 e[2] = {0x55, cursor};
    u8 p[PATH_SIZE];

    if ((unsigned long)entry & 3)
        die("unaligned entry");
    memset(p, 0x77, sizeof p);
    memcpy(p + 69, &cur_dir, 4);
    if (op == PLACE_GET) {
        if (cursor < 0)
            die("place without a current entry");
        if (path)
            memcpy(path, p, sizeof p);
        memcpy(entry, e, sizeof e);
        return 1;
    }
    if (op != PLACE_SET || !path)
        die("bad place call");
    memcpy(&cur_dir, (u8 *)path + 69, 4);
    memcpy(e, entry, sizeof e);
    if (cur_dir < 0 || cur_dir >= CARD || e[0] != 0x55 || e[1] >= CARD)
        die("jump to garbage");
    cursor = e[1];
    return t[cur_dir].kind != 'X';
}

/* The index file. As on the player: one size for life, whole sectors, one handle here. */
#define HANDLE      0x4321
static u8 *disk;
static u32 disk_size, disk_pos, opened;
static long writes_left = -1;
static int read_only, open_mode;
static unsigned long written, opens;

static void check_name(void *name)
{
    static const u16 want[] = {0xfeff, 'S', 'H', 'U', 'F', 'F', 'L', 'E', '.', 'I', 'D', 'X', 0};

    if (cur_dir != 0)
        die("index file outside the root");
    if (memcmp(name, want, sizeof want))
        die("bad file name");
}

u32 test_open(void *name, u32 mode)
{
    check_name(name);
    if (opened)
        die("file already open");
    if (!disk)
        return 0;
    opens++;
    opened = 1;
    open_mode = mode;
    disk_pos = 0;
    return HANDLE;
}

u32 test_create(void *name, u32 size)
{
    check_name(name);
    if (opened || disk || size % SECTOR)
        die("bad create");
    if (read_only)
        return 0;
    disk = malloc(size);
    memset(disk, 0xe5, size);
    disk_size = size;
    opened = 1;
    return HANDLE;
}

static void check_file(u32 file)
{
    if (file != HANDLE || !opened)
        die("bad file handle");
}

void test_close(u32 file) { check_file(file); opened = 0; }

void test_seek(u32 offset, u32 file)
{
    check_file(file);
    if (offset % SECTOR)
        die("unaligned seek");
    disk_pos = offset;
}

void test_read(void *buffer, u32 file)
{
    check_file(file);
    if (disk_pos + SECTOR <= disk_size)
        memcpy(buffer, disk + disk_pos, SECTOR);
    disk_pos += SECTOR;
}

/* The directory cursor does not survive a write: the code must restore its place. */
void test_write(void *buffer, u32 file)
{
    check_file(file);
    if (open_mode != OPEN_MODIFY)
        die("write to a file open for reading");
    written++;
    if (disk_pos + SECTOR <= disk_size && writes_left)
        memcpy(disk + disk_pos, buffer, SECTOR);
    if (writes_left > 0)
        writes_left--;
    disk_pos += SECTOR;
    cur_dir = 0;
    cursor = -1;
}

static void power_on(void)
{
    *STATE = (struct state){{0xdead, 0xbeef, 1, 2}, 3, 4, 5, 6, 7};     /* garbage */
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
    int c, n = 0, cap = CARD, dir = 0, songs = 0, a, *last = calloc(cap, sizeof *last);

#ifdef CHIP
    load_chip();
#endif
    power_on();
    SHUFFLE = 1;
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
        case 'z': power_on(); break;
        case 'x': free(disk); disk = 0; break;
        case 'r': read_only = 1; break;
        case 'w': writes_left = k; break;
        case 'c': disk[k * SECTOR + 100] ^= 1; break;
        case 't': disk_size = k * SECTOR; break;
        case 'D': for (c = 1; c <= n; c++) if (t[c].id == k) t[t[c].parent].kind = '-';
            for (c = 1; c <= n; c++) if (t[t[c].parent].kind == '-') t[c].kind = '-';
            break;
        case 'd': for (c = 1; c <= n; c++) if (t[c].id == k) t[c].kind = '-'; break;
        }
    }
    if (opened)
        die("file left open");
    printf("reads %lu\nindex %lu %lu\n", reads, written, opens);
    return 0;
}
