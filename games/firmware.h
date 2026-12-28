/* Stock tools.ap (170301-AG-A20-V1.2) addresses used by the games. */
typedef unsigned int u32;
typedef unsigned short u16;
typedef unsigned char u8;
typedef signed char s8;
typedef signed short s16;

struct region { u16 x, y, width, height; };
struct key_msg { u8 type, reserved, key, reserved2; u16 action; };  /* input_gui_msg_t, padded */
struct app_msg { u32 words[4]; };                                   /* private_msg_t, padded */

#define KEY_PREV    4
#define KEY_NEXT    6
#define KEY_ENTER   5
#define KEY_DOWN    7               /* as in the main menu: 7 goes to the next row, 9 to the previous one */
#define KEY_UP      9
#define KEY_RETURN  0x80
#define GAME_KEY(k)  ((k) < 10 ? 0x2f0 >> (k) & 1 : (k) == KEY_RETURN)       /* one of the above */
#define PRESSED     0x2000
#define HELD        0x0800
#define RELEASED    0x0400          /* after a short press */

/* Messages for the application, in the first word: the clock or a dark screen takes the display. The
 * key that ends it does not reach the application, which is told to draw again. */
#define SCREEN_SAVER(m) (((m)->words[0] & ~1u) == 0x104)

/* Settings area of a camera application that this player does not have, and what follows it, that no
 * application uses. A write takes a sector. */
#define SAVE_BLOCKS     0x3c00
#define SAVE_SNAKE      0x3e00
#define SAVE_2048       0x4000
#define SAVE_PUSHER     0x4200
#define SAVE_BREAKER    0x4400
#define SAVE_RECORDS    0x4600

#define RESULT_NULL     0
#define RESULT_MAIN     0x8006      /* the main function answers it by opening the main menu */
#define RESULT_IGNORE   0x8013
#define RESULT_REDRAW   0x8014

#ifdef TEST
#include "games_test_firmware.h"
#else
/* Bit 0 of a code address selects MIPS16. */
typedef u32 (*entry_fn)(u32, u32, u32, u32);
#define KERNEL(a, f)        (((entry_fn)0xbfc1f1a9)((a), 0, 0, (f)))
#define UI(a, f)            (((entry_fn)0xbfc1f1ad)((a), 0, 0, (f)))
#define CLOCK()             KERNEL(0, 0x1c)         /* milliseconds */
#define RANDOM()            KERNEL(0, 0x35)
#define WAIT_10MS()         ((void)KERNEL(1, 0x31))
#define VM_READ(p, a, size) ((void)((entry_fn)0xbfc1f1a9)((u32)(p), (a), (size), 0x12))
#define VM_WRITE(p, a)      ((void)((entry_fn)0xbfc1f1a9)((u32)(p), (a), 0, 0x13))
#define SET_COLOR(c)        ((void)UI((c), 20))     /* background colour, RGB565 */
#define FILL(r)             ((void)UI((u32)(r), 18))
#define GET_KEY(m)          ((u8)((u32 (*)(struct key_msg *))0xbfc1ef1d)(m))
#define GET_APP_MSG(m)      ((u8)((u32 (*)(struct app_msg *))0xbfc1efc1)(m))
#define DISPATCH(m)         ((u16)((u32 (*)(struct app_msg *))0xbfc1f0e5)(m))
/* The system's own keys: lock, volume, power. */
#define KEY_EVENT(m, e)     ((u8)((u32 (*)(struct key_msg *, u32 *, u32))0x4855fa65)((m), (e), 0))
#define SYSTEM_BOX(e)       ((u16)((u32 (*)(u32))0x48c1f801)(e))
#endif
