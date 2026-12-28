/* What the banks of the games share. Each bank keeps its own constant tables: reading data of another
 * bank would swap it in over the running code, for ever. That includes texts and pointers to them. */
#pragma once
#include "firmware.h"

#define CELL        8
#define BLACK       0
#define GREY        0x8410
#define WHITE       0xffff
#define NOINLINE    static __attribute__((noinline))

/* The games. They return RESULT_MAIN to go back to the menu of games. */
u32 blocks(void);
u32 snake(void);
u32 game_2048(void);
u32 pusher(void);
u32 breaker(void);

/* common.c */
u32 games(void);
void draw_number(u32 value, u32 x, u32 y);
void draw_centered(u32 value, u32 x, u32 y, u32 color);
void draw_message(u32 message, u32 width);     /* 0 pause, 1 game over, 2 solved */
void draw_top(u32 level);                       /* 0 "SCORE", 1 "LEVEL" */
void draw_blocks_frame(void);
void draw_blocks_panel(const void *game, u32 next_shape, u32 next_color);
/* A saved game is a struct whose first word is the score, for the record, and the last one a checksum. */
u32 load_game(void *game, u32 size, u32 address);
void save_game(void *game, u32 size, u32 address, u32 over);
void end_game(const void *game, u32 address);   /* the message and the record */

#define GAMES       5
struct records { u32 best[GAMES], check; };     /* in the order of the menu and of the saved games */

NOINLINE void fill(u32 x, u32 y, u32 width, u32 height, u32 color)
{
    struct region r;

    r.x = x;
    r.y = y;
    r.width = width;
    r.height = height;
    SET_COLOR(color);
    FILL(&r);
}

/*
 * Get a key for the application, 0 if there is none, and let the system deal with its own keys and
 * messages. Every bank has its copy, because it runs all the time.
 */
NOINLINE u32 poll(struct key_msg *key, u8 *paused)
{
    struct app_msg msg;
    u32 event, result = RESULT_NULL;

    if (GET_KEY(key) != 1) {
        key->key = 0;
    } else if (!GAME_KEY(key->key)) {
        if (KEY_EVENT(key, &event) == 1)
            result = SYSTEM_BOX((u16)event);
        key->key = 0;
    }
    if (result == RESULT_NULL && GET_APP_MSG(&msg) == 1) {
        if (SCREEN_SAVER(&msg)) {
            *paused = 1;
            /* The clock does not cover the top and the bottom of the screen. */
            fill(0, 0, 128, 160, BLACK);
        }
        result = DISPATCH(&msg);
    }
    return result == RESULT_IGNORE ? RESULT_NULL : result;
}
