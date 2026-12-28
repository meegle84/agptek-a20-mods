/* Snake (bank 0x401dfe00). The snake turns with the four arrows and dies at the edges of the screen. */
#include "common.h"

#define WIDTH       16
#define HEIGHT      18
#define TOP         16              /* the score is above the board */
#define EMPTY       0
#define FOOD        5
#define START       3               /* length of a new snake */

/* Ways: 0 up, 1 right, 2 down, 3 left. */
struct game {
    u32 score;                      /* food eaten */
    /* One value per nibble: a cell of the snake has 1 + the way to the next one, towards the head. */
    u8 board[HEIGHT][WIDTH / 2];
    u32 last_step;
    u8 head_x, head_y, tail_x, tail_y;
    u8 way;
    u8 turns, turn[2];              /* turns not made yet, the first one first */
    u8 over, paused;
    u32 check;
};

static const s8 step_x[4] = {0, 1, 0, -1}, step_y[4] = {-1, 0, 1, 0};

NOINLINE u32 get_cell(struct game *g, u32 x, u32 y)
{
    return g->board[y][x >> 1] >> ((x & 1) * 4) & 15;
}

NOINLINE void draw_cell(u32 x, u32 y, u32 color)
{
    fill(x * CELL, TOP + y * CELL, CELL - 1, CELL - 1, color);
}

NOINLINE void show_cell(struct game *g, u32 x, u32 y)
{
    u32 value = get_cell(g, x, y);

    draw_cell(x, y, value == EMPTY ? BLACK : value == FOOD ? 0xf800 : 0x07e0);
}

NOINLINE void set_cell(struct game *g, u32 x, u32 y, u32 value)
{
    u8 *p = &g->board[y][x >> 1];
    u32 shift = (x & 1) * 4;

    *p = (*p & ~(15 << shift)) | value << shift;
}

NOINLINE void draw_head(struct game *g)
{
    draw_cell(g->head_x, g->head_y, 0xffe0);
    draw_number(g->score, 118, 2);
}

NOINLINE void draw_all(struct game *g)
{
    u32 x, y;

    draw_top(0);
    for (y = 0; y < HEIGHT; y++)
        for (x = 0; x < WIDTH; x++)
            if (get_cell(g, x, y))
                show_cell(g, x, y);
    draw_head(g);
    if (g->over || g->paused)
        draw_message(g->over, 128);
}

/* Put food in a random empty cell. Return 0 if there is none: the snake fills the board. */
NOINLINE u32 add_food(struct game *g)
{
    u32 empty = WIDTH * HEIGHT - START - g->score, x, y, n;

    if (!empty)
        return 0;
    n = RANDOM() % empty;
    for (y = 0; y < HEIGHT; y++)
        for (x = 0; x < WIDTH; x++)
            if (!get_cell(g, x, y) && !n--) {
                set_cell(g, x, y, FOOD);
                show_cell(g, x, y);
                return 1;
            }
    return 0;
}

NOINLINE void new_game(struct game *g)
{
    u8 *p = (u8 *)g;
    u32 i;

    for (i = 0; i < sizeof(*g); i++)
        p[i] = 0;
    g->way = 1;
    g->tail_x = 4;
    g->head_x = 4 + START - 1;
    g->head_y = g->tail_y = HEIGHT / 2;
    for (i = 0; i < START; i++)
        set_cell(g, 4 + i, HEIGHT / 2, 1 + 1);
    add_food(g);
    draw_all(g);
    g->last_step = CLOCK();
}

/* Keep up to two turns, so that two quick presses make a U turn. */
NOINLINE void press(struct game *g, u32 key, u32 action)
{
    u32 way = key == KEY_UP ? 0 : key == KEY_NEXT ? 1 : key == KEY_DOWN ? 2 : 3;
    u32 last = g->turns ? g->turn[g->turns - 1] : g->way;

    if (key != KEY_ENTER && action & PRESSED && g->turns < 2 && (way ^ last) & 1)
        g->turn[g->turns++] = way;
}

NOINLINE u32 step_time(struct game *g)
{
    return g->score < 42 ? 250 - g->score * 4 : 82;
}

NOINLINE void end(struct game *g)
{
    g->over = 1;
    end_game(g, SAVE_SNAKE);
}

NOINLINE void step(struct game *g)
{
    u32 x, y, cell, way, tail_x = g->tail_x, tail_y = g->tail_y;

    g->last_step = CLOCK();
    if (g->turns) {
        g->way = g->turn[0];
        g->turn[0] = g->turn[1];
        g->turns--;
    }
    x = g->head_x + step_x[g->way];
    y = g->head_y + step_y[g->way];
    if (x >= WIDTH || y >= HEIGHT) {
        end(g);
        return;
    }
    cell = get_cell(g, x, y);
    /* The tail leaves its cell in the same step. */
    if (cell != EMPTY && cell != FOOD && (x != tail_x || y != tail_y)) {
        end(g);
        return;
    }
    set_cell(g, g->head_x, g->head_y, 1 + g->way);
    show_cell(g, g->head_x, g->head_y);
    if (cell != FOOD) {
        way = get_cell(g, tail_x, tail_y) - 1;
        set_cell(g, tail_x, tail_y, EMPTY);
        show_cell(g, tail_x, tail_y);
        g->tail_x = tail_x + step_x[way];
        g->tail_y = tail_y + step_y[way];
    }
    set_cell(g, x, y, 1 + g->way);
    g->head_x = x;
    g->head_y = y;
    if (cell == FOOD)
        g->score++;
    draw_head(g);
    if (cell == FOOD && !add_food(g))
        end(g);
}

#include "loop.h"

u32 snake(void)
{
    struct game g;

    return run(&g, SAVE_SNAKE);
}
