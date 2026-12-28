/* Host replacements for the A20 functions that the games call. See games_system.h. */
u32 test_clock(void), test_random(void);
void test_vm_read(void *, u32, u32), test_vm_write(void *, u32);
void test_wait(void), test_color(u32), test_fill(struct region *);
u32 test_key(struct key_msg *), test_app_msg(struct app_msg *), test_key_event(u32 *), test_box(u32);

#define CLOCK()             test_clock()
#define RANDOM()            test_random()
#define WAIT_10MS()         test_wait()
#define VM_READ(p, a, size) test_vm_read(p, a, size)
#define VM_WRITE(p, a)      test_vm_write(p, a)
#define SET_COLOR(c)        test_color(c)
#define FILL(r)             test_fill(r)
#define GET_KEY(m)          test_key(m)
#define GET_APP_MSG(m)      test_app_msg(m)
/* The screen saver messages (0x104, 0x105) need nothing more from the game. */
#define DISPATCH(m)         ((m)->words[0] >> 1 == 0x82 ? RESULT_NULL : (m)->words[0])
#define KEY_EVENT(m, e)     test_key_event(e)
#define SYSTEM_BOX(e)       test_box(e)
