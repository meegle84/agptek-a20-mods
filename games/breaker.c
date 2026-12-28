/* Breaker (bank 0x4035fe00). Left and right move the paddle while they are down; the centre key serves. */
#include "common.h"

#define TOP         16              /* the score and the lives are above the field */
#define ROWS        6
#define WALL        28              /* top of the bricks, which are 16x6 */
#define PADDLE      24
#define PADDLE_Y    150
#define BALL        3
#define ONE         16              /* the ball moves in 1/16 of a pixel */
#define STEP_TIME   20
#define SPEED       3               /* pixels that the paddle moves in a step */

struct game {
    u32 score;
    u32 last_step;
    s16 x, y;                       /* of the ball, in 1/16 */
    s8 dx, dy;
    u8 bricks[ROWS];                /* one bit per brick */
    u8 paddle, level, lives;
    s8 moving;                      /* -1 left, 1 right */
    u8 held;                        /* the ball is on the paddle */
    u8 over, paused, unused;
    u32 check;
};

static const u16 colors[ROWS] = {0xf800, 0xfc00, 0xffe0, 0x07e0, 0x07ff, 0x841f};

NOINLINE void draw_ball(struct game *g, u32 color)
{
    fill(g->x / ONE, g->y / ONE, BALL, BALL, color);
}

NOINLINE void draw_brick(u32 x, u32 row, u32 color)
{
    fill(x * 16, WALL + row * 6, 15, 5, color);
}

NOINLINE void draw_lives(struct game *g)
{
    u32 i;

    for (i = 0; i < 3; i++)
        fill(48 + i * 8, 4, 5, 5, i < g->lives ? WHITE : BLACK);
}

NOINLINE void draw_all(struct game *g)
{
    u32 x, row;

    g->moving = 0;                  /* the key may go up while the game is paused */
    draw_top(0);
    draw_number(g->score, 118, 2);
    draw_lives(g);
    for (row = 0; row < ROWS; row++)
        for (x = 0; x < 8; x++)
            if (g->bricks[row] >> x & 1)
                draw_brick(x, row, colors[row]);
    fill(g->paddle, PADDLE_Y, PADDLE, 4, WHITE);
    draw_ball(g, WHITE);
    if (g->over || g->paused)
        draw_message(g->over, 128);
}

/* The ball waits in the middle of the paddle. */
NOINLINE void hold(struct game *g)
{
    g->held = 1;
    g->x = (g->paddle + (PADDLE - BALL) / 2) * ONE;
    g->y = (PADDLE_Y - BALL) * ONE;
}

NOINLINE void new_wall(struct game *g)
{
    u32 row;

    g->level++;
    for (row = 0; row < ROWS; row++)
        g->bricks[row] = 0xff;
    hold(g);
    draw_all(g);
}

NOINLINE void new_game(struct game *g)
{
    u8 *p = (u8 *)g;
    u32 i;

    for (i = 0; i < sizeof(*g); i++)
        p[i] = 0;
    g->lives = 3;
    g->paddle = (128 - PADDLE) / 2;
    new_wall(g);
    g->last_step = CLOCK();
}

NOINLINE void press(struct game *g, u32 key, u32 action)
{
    if (key == KEY_PREV || key == KEY_NEXT) {
        g->moving = !(action & (PRESSED | HELD)) ? 0 : key == KEY_PREV ? -1 : 1;
    } else if (key == KEY_ENTER && action & PRESSED && g->held) {
        g->held = 0;
        g->dy = g->level < 6 ? -20 - g->level * 4 : -44;
        g->dx = RANDOM() & 1 ? 12 : -12;
    }
}

/* Take the brick at a point of the screen. Return 1 if there was one. */
NOINLINE u32 hit(struct game *g, u32 x, u32 y)
{
    u32 row = (y - WALL) / 6;

    x /= 16;
    if (y < WALL || row >= ROWS || !(g->bricks[row] >> x & 1))
        return 0;
    g->bricks[row] &= ~(1 << x);
    g->score += ROWS - row;
    draw_brick(x, row, BLACK);
    return 1;
}

/* The bricks under the four corners of the ball. */
NOINLINE u32 hit_any(struct game *g, u32 x, u32 y)
{
    u32 n = hit(g, x, y);

    n |= hit(g, x + BALL - 1, y);
    n |= hit(g, x, y + BALL - 1);
    return n | hit(g, x + BALL - 1, y + BALL - 1);
}

NOINLINE void move_paddle(struct game *g)
{
    int x = g->paddle + g->moving * SPEED;

    if (x < 0)
        x = 0;
    if (x > 128 - PADDLE)
        x = 128 - PADDLE;
    if (x == g->paddle)
        return;
    /* Only the two ends change. */
    if (x > g->paddle) {
        fill(g->paddle, PADDLE_Y, x - g->paddle, 4, BLACK);
        fill(g->paddle + PADDLE, PADDLE_Y, x - g->paddle, 4, WHITE);
    } else {
        fill(x + PADDLE, PADDLE_Y, g->paddle - x, 4, BLACK);
        fill(x, PADDLE_Y, g->paddle - x, 4, WHITE);
    }
    g->paddle = x;
}

/* Move the ball one way and then the other, so it knows which side it hits. */
NOINLINE void move_ball(struct game *g)
{
    int x = g->x + g->dx, y = g->y + g->dy, off;

    if (x < 0 || x > (128 - BALL) * ONE || hit_any(g, x / ONE, g->y / ONE)) {
        g->dx = -g->dx;
        x = g->x;
    }
    g->x = x;
    if (y < TOP * ONE || hit_any(g, x / ONE, y / ONE)) {
        g->dy = -g->dy;
        y = g->y;
    }
    off = x / ONE + BALL - g->paddle;
    if (g->dy > 0 && y > (PADDLE_Y - BALL) * ONE && y < (PADDLE_Y + 4) * ONE && off > 0 && off < PADDLE + BALL) {
        /* The nearer to an end of the paddle, the more to that side. */
        g->dy = -g->dy;
        g->dx = (off - (PADDLE + BALL) / 2) * 2;
        y = (PADDLE_Y - BALL) * ONE;
    }
    g->y = y;
}

NOINLINE void step(struct game *g)
{
    u32 row, left = 0, score = g->score;

    g->last_step = CLOCK();
    if (g->held && !g->moving)
        return;
    draw_ball(g, BLACK);
    move_paddle(g);
    if (g->held)
        hold(g);
    else
        move_ball(g);
    if (g->y > (160 - BALL) * ONE) {
        hold(g);
        g->over = !--g->lives;
        draw_lives(g);
    }
    draw_ball(g, WHITE);
    if (g->over)
        end_game(g, SAVE_BREAKER);
    if (g->score == score)
        return;
    draw_number(g->score, 118, 2);
    for (row = 0; row < ROWS; row++)
        left |= g->bricks[row];
    if (!left)
        new_wall(g);
}

#define step_time(g)    STEP_TIME
#define KEY_ACTIONS     0x3f00      /* also when a key goes up */
#include "loop.h"

u32 breaker(void)
{
    struct game g;

    return run(&g, SAVE_BREAKER);
}
