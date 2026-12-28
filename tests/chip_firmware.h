/*
 * Runs the compiled bank of the patched mengine.ap under qemu-mipsel, at its real address.
 * The stock functions it calls are MIPS16 stubs, at their real addresses, that jump to the
 * harness. qemu's user mode has no memory above 2 GB, so the test clears the top 3 bits of the
 * chip's RAM and ROM addresses (0x9fc1xxxx, 0xbfc1xxxx) in the bank before it gets here.
 */
#include <sys/mman.h>
#include "../shuffle/firmware.h"

#define NO_MARK     0xffff
#define RAM(type, address)  (*(volatile type *)((address) & 0x1fffffff))
#undef STATE
#undef FSEL_ERROR
#undef LAYER
#undef SHUFFLE
#undef FILE_NO
#undef FILE_TOTAL
#undef VFS_MOUNT
#undef SONG_TYPES
#undef MARK
#define STATE       (&RAM(struct state, 0x9fc1dce4))
#define FSEL_ERROR  RAM(u8, 0x9fc1dc19)
#define LAYER       RAM(u8, 0x9fc1dc1a)
#define SHUFFLE     RAM(u8, 0x9fc1dc1b)
#define FILE_NO     RAM(u16, 0x9fc1dc1c)
#define FILE_TOTAL  RAM(u16, 0x9fc1dc1e)
#define VFS_MOUNT   RAM(u32, 0x9fc1dc2c)
#define SONG_TYPES  RAM(u32, 0x9fc1dc34)
#define MARK        RAM(u16, 0x9fc1dc38)
#define MOUNT       0x12345678

static void die(const char *why);
u32 test_random(void), test_find(int, u32), test_select(void *, u16);
u32 test_stock_next(void *), test_stock_prev(void *);
int test_cd(int);
u32 test_place(void *, void *, int), test_open(void *, u32), test_create(void *, u32);
void test_close(u32), test_seek(u32, u32), test_read(void *, u32), test_write(void *, u32);
void test_root(void);

static select_fn next_song, prev_song;

static u32 chip_kernel(u32 a, u32 b, u32 c, u32 f)
{
    if (a || b || c || (f != 0x1c && f != 0x35))
        die("bad kernel call");
    return test_random();
}

/* Real callers read the low byte only for cd and place, so the rest is garbage here. */
static u32 chip_vfs(u32 mount, u32 a, u32 b, u32 c, u32 f)
{
    if (mount != MOUNT)
        die("bad mount");
    if (((f <= 1 || f == 11) && b) || ((f == 0 || (f >= 5 && f <= 7)) && c) || (f == 7 && b)
        || ((f == 13 || f == 14) && b != SECTOR))
        die("bad vfs argument");
    switch (f) {
    case 0: return 0xabcdef00 | test_cd(a);
    case 1: return test_find(a, c);
    case 3: return 0xabcdef00 | test_place((void *)a, (void *)b, c);
    case 5: return test_open((void *)a, b);
    case 6: return test_create((void *)a, b);
    case 7: test_close(a); return 1;
    case 11: test_seek(a, c); return 1;
    case 13: test_read((void *)a, c); return SECTOR;
    case 14: test_write((void *)a, c); return SECTOR;
    }
    die("bad vfs call");
    return 0;
}

static void map(u32 address)
{
    u32 page = address & ~0xfffu;

    if (mmap((void *)page, 0x2000, PROT_READ | PROT_WRITE | PROT_EXEC,
             MAP_FIXED | MAP_PRIVATE | MAP_ANONYMOUS, -1, 0) != (void *)page)
        die("mmap failed");
}

/* b body; body: lw $2, target; jr $2; move $25, $2 (the harness is PIC). The branch lets entries sit 4 bytes apart. */
static void stub(u32 address, u32 body, void *target)
{
    *(u16 *)address = 0x1000 | (body - address - 2) / 2;
    ((u16 *)body)[0] = 0xb202;
    ((u16 *)body)[1] = 0xea00;
    ((u16 *)body)[2] = 0x653a;
    ((void **)body)[2] = target;
}

static void load_chip(void)
{
    FILE *f = fopen("/tmp/bank.bin", "rb");
    u32 header[3];                          /* address, next_song, prev_song */

    if (!f || fread(header, sizeof header, 1, f) != 1)
        die("no bank");
    map(header[0]);
    fread((void *)header[0], 1, 0x1000, f);
    fclose(f);
    next_song = (select_fn)(header[1] | 1);
    prev_song = (select_fn)(header[2] | 1);
    map(0x1fc1d000);                        /* RAM variables and ROM entries */
    map(0x7a068a34);
    map(0x7b0ea1f8);
    map(0x7b06a200);
    map(0x7b0aa298);
    VFS_MOUNT = MOUNT;
    SONG_TYPES = 2;
    stub(0x1fc1ed90, 0x1fc1eda0, chip_kernel);
    stub(0x1fc1ed94, 0x1fc1edb0, chip_vfs);
    stub(0x7a068a34, 0x7a068a44, test_root);
    stub(0x7b0ea1f8, 0x7b0ea208, test_select);
    stub(0x7b06a200, 0x7b06a210, test_stock_next);
    stub(0x7b0aa298, 0x7b0aa2a8, test_stock_prev);
    __builtin___clear_cache((char *)header[0], (char *)header[0] + 0x1000);
}
