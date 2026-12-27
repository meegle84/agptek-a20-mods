/* Host replacements for the player addresses in shuffle/firmware.h, backed by folder_shuffle_harness.c. */
extern volatile struct state test_state;
extern volatile u8 FSEL_ERROR, LAYER, SHUFFLE;
extern volatile u16 FILE_NO, FILE_TOTAL, MARK;
u32 test_random(void);
u32 test_find(int op, u32 type);
int test_cd(int where);
void test_root(void);
u32 test_select(void *out, u16 n);
u32 test_stock_next(void *out), test_stock_prev(void *out);

#define STATE               (&test_state)
#define SONG_TYPES          2
#define CLOCK()             test_random()
#define RANDOM()            test_random()
#define VFS_CD(where)       test_cd(where)
#define VFS_FIND(op, t)     test_find((op), (t))
#define GO_ROOT()           test_root()
#define SELECT_SONG(o, n)   test_select((o), (n))
#define STOCK_NEXT          test_stock_next
#define STOCK_PREV          test_stock_prev
