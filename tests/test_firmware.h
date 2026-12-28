/* Host replacements for the player addresses in shuffle/firmware.h, backed by folder_shuffle_harness.c. */
extern volatile struct state test_state;
extern volatile u8 FSEL_ERROR, LAYER, SHUFFLE;
extern volatile u16 FILE_NO, FILE_TOTAL, MARK;
u32 test_random(void);
u32 test_find(int op, u32 type);
int test_cd(int where);
void test_root(void);
u32 test_place(void *path, void *entry, int op);
u32 test_open(void *name, u32 mode), test_create(void *name, u32 size);
void test_close(u32 file), test_seek(u32 offset, u32 file);
void test_read(void *buffer, u32 file), test_write(void *buffer, u32 file);
extern struct sector test_io;
extern u32 test_entry[2];
u32 test_select(void *out, u16 n);
u32 test_stock_next(void *out), test_stock_prev(void *out);

#define STATE               (&test_state)
#define SONG_TYPES          2
#define CLOCK()             test_random()
#define RANDOM()            test_random()
#define VFS_CD(where)       test_cd(where)
#define VFS_FIND(op, t)     test_find((op), (t))
#define IO                  (&test_io)
#define ENTRY               test_entry
#define VFS_PLACE(p, e, op) test_place((p), (e), (op))
#define VFS_OPEN(n, mode)   test_open((n), (mode))
#define VFS_CREATE(n, size) test_create((n), (size))
#define VFS_CLOSE(f)        test_close(f)
#define VFS_SEEK(o, f)      test_seek((o), (f))
#define VFS_READ(b, f)      test_read((b), (f))
#define VFS_WRITE(b, f)     test_write((b), (f))
#define GO_ROOT()           test_root()
#define SELECT_SONG(o, n)   test_select((o), (n))
#define STOCK_NEXT          test_stock_next
#define STOCK_PREV          test_stock_prev
