/* Stock mengine.ap (170301-AG-A20-V1.2) addresses used by folder_shuffle.c. */
typedef unsigned int u32;
typedef unsigned short u16;
typedef unsigned char u8;
typedef u32 (*select_fn)(void *);

/* 16 of the 28 unused bytes between the engine's variables and the FM driver's. */
struct state {
    u16 key[4];
    u16 folders;
    u16 pos;
    u16 round;
    u16 sum;                        /* checksum of the fields above */
};
#define STATE_WORDS 7

#define DIR_NEXT    0x80
#define DIR_HEAD    0x82
#define CD_SUB      '/'
#define CD_BACK     '|'
#define FOLDERS     1

#ifdef TEST
#include "test_firmware.h"
#else
#define STATE       ((volatile struct state *)0x9fc1dce4)
#define FSEL_ERROR  (*(volatile u8 *)0x9fc1dc19)
#define LAYER       (*(volatile u8 *)0x9fc1dc1a)
#define SHUFFLE     (*(volatile u8 *)0x9fc1dc1b)
#define FILE_NO     (*(volatile u16 *)0x9fc1dc1c)
#define FILE_TOTAL  (*(volatile u16 *)0x9fc1dc1e)
#define VFS_MOUNT   (*(volatile u32 *)0x9fc1dc2c)
#define SONG_TYPES  (*(volatile u32 *)0x9fc1dc34)
#define MARK        (*(volatile u16 *)0x9fc1dc38)   /* save_read_offset: unused in folder view */

/* Bit 0 of a code address selects MIPS16. */
#define KERNEL(f)       (((u32 (*)(u32, u32, u32, u32))0xbfc1ed91)(0, 0, 0, (f)))
#define CLOCK()         KERNEL(0x1c)
#define RANDOM()        KERNEL(0x35)
#define VFS(a, b, f)    (((u32 (*)(u32, u32, u32, u32, u32))0xbfc1ed95)(VFS_MOUNT, (a), 0, (b), (f)))
#define VFS_CD(where)   ((u8)VFS((where), 0, 0))
#define VFS_FIND(op, t) VFS((op), (t), 1)
#define GO_ROOT()       (((void (*)(void))0x7a068a35)())            /* init_fsel_sysdata */
#define SELECT_SONG(out, n) (((u32 (*)(void *, u16))0x7b0ea1f9)((out), (n)))    /* dir_get_byno */
#define STOCK_NEXT      ((select_fn)0x7b06a201)     /* dir_next_layer */
#define STOCK_PREV      ((select_fn)0x7b0aa299)     /* dir_prev_layer */
#endif
