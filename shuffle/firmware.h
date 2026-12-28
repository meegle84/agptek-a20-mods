/* Stock mengine.ap (170301-AG-A20-V1.2) addresses used by folder_shuffle.c. */
typedef unsigned int u32;
typedef unsigned short u16;
typedef unsigned char u8;
typedef u32 (*select_fn)(void *);

/* 18 of the 28 unused bytes between the engine's variables and the FM driver's. */
struct state {
    u16 key[4];
    u16 folders;
    u16 pos;
    u16 round;
    u16 build;                      /* build number of the index in use, 0 = no index */
    u16 sum;                        /* checksum of the fields above */
};
#define STATE_WORDS 4               /* 32-bit words before the checksum */

/* What the file system needs to come back to a place: one folder of the path per layer. */
#define PATH_SIZE   73

/* SHUFFLE.IDX: a header sector, then one record per folder with songs, 6 per sector. */
struct record {
    u8 path[PATH_SIZE];             /* first, so it is aligned */
    u8 layer;
    u16 unused;
    u32 entry[2];                   /* place of the folder's first song */
};
#define PER_SECTOR  6
struct sector {
    union {
        struct record record[PER_SECTOR];
        u32 folders;                /* header sector */
        u32 name[7];                /* file name for the open and create calls */
    };
    u32 build;
    u32 sum;                        /* checksum of the words above */
};
#define SECTOR      512
typedef char sector_size_check[sizeof(struct sector) == SECTOR ? 1 : -1];

#define DIR_NEXT    0x80
#define DIR_HEAD    0x82
#define CD_SUB      '/'
#define CD_BACK     '|'
#define FOLDERS     1
#define PLACE_GET   0
#define PLACE_SET   1
#define OPEN_READ   0
#define OPEN_MODIFY 2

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

/* Buffers of the list views (fsel_temp_buf, pfile_offset_buffer), unused in folder view except
 * inside stock calls. They live in the bank of init_fsel_sysdata, so they
 * last until another bank of the 0x7a group is called. */
#define IO          ((struct sector *)0x7a068c3c)
#define ENTRY       ((u32 *)0x7a068e88)

/* Bit 0 of a code address selects MIPS16. */
#define KERNEL(f)       (((u32 (*)(u32, u32, u32, u32))0xbfc1ed91)(0, 0, 0, (f)))
#define CLOCK()         KERNEL(0x1c)
#define RANDOM()        KERNEL(0x35)
#define VFS(a, b, c, f) (((u32 (*)(u32, u32, u32, u32, u32))0xbfc1ed95)(VFS_MOUNT, (u32)(a), (u32)(b), (u32)(c), (f)))
#define VFS_CD(where)   ((u8)VFS((where), 0, 0, 0))
#define VFS_FIND(op, t) VFS((op), 0, (t), 1)
#define VFS_PLACE(path, entry, op)  VFS((path), (entry), (op), 3)     /* result in the low byte */
#define VFS_OPEN(name, mode)        VFS((name), (mode), 0, 5)
#define VFS_CREATE(name, size)      VFS((name), (size), 0, 6)
#define VFS_CLOSE(file)             VFS((file), 0, 0, 7)
#define VFS_SEEK(offset, file)      VFS((offset), 0, (file), 11)
#define VFS_READ(buffer, file)      VFS((buffer), SECTOR, (file), 13)
#define VFS_WRITE(buffer, file)     VFS((buffer), SECTOR, (file), 14)
#define GO_ROOT()       (((void (*)(void))0x7a068a35)())            /* init_fsel_sysdata */
#define SELECT_SONG(out, n) (((u32 (*)(void *, u16))0x7b0ea1f9)((out), (n)))    /* dir_get_byno */
#define STOCK_NEXT      ((select_fn)0x7b06a201)     /* dir_next_layer */
#define STOCK_PREV      ((select_fn)0x7b0aa299)     /* dir_prev_layer */
#endif
