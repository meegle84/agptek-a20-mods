/* Pusher (bank 0x4031fe00). Push every box to a goal. The centre key takes a move back; held down, it
 * starts the level again. */
#include "common.h"

#define TILE        12
#define LEFT        4               /* the level with its edge is 10x10 tiles */
#define TOP         28
#define LEVELS      20
#define MOVES       64              /* that can be taken back */
#define SOLVED_TIME 1000            /* milliseconds before the next level */

struct game {
    u32 score;                      /* levels solved, once this one is */
    u32 last_step;
    u8 level;
    u8 box[4];
    u8 player;
    u8 solved;
    u8 moves, last;                 /* how many are kept, and where the next one goes */
    u8 move[MOVES];                 /* the way, + 4 if it pushed a box */
    u8 over, paused, unused;
    u32 check;
};

/* 8x8 cells, numbered by rows. A row of walls has the first cell in bit 0. 255 = no box or goal.
 * Made for this game; tests/test_games.py solves them all. */
static const struct level { u8 walls[8], box[4], goal[4], player; } levels[LEVELS] = {
    {{0xff, 0xef, 0x8f, 0xc7, 0x0f, 0x0f, 0xff, 0xff}, {20, 38, 255, 255}, {22, 36, 255, 255}, 12},
    {{0xff, 0xff, 0xff, 0x8f, 0x83, 0xc3, 0xc3, 0xff}, {43, 44, 255, 255}, {28, 38, 255, 255}, 28},
    {{0xff, 0xff, 0xff, 0xff, 0x0f, 0x0f, 0x9f, 0x0f}, {46, 54, 255, 255}, {44, 60, 255, 255}, 36},
    {{0xff, 0xff, 0xc3, 0xe3, 0xe3, 0xe3, 0xf3, 0xff}, {35, 43, 255, 255}, {18, 21, 255, 255}, 18},
    {{0xff, 0xff, 0xff, 0xe7, 0x07, 0x07, 0x3f, 0xff}, {44, 46, 255, 255}, {27, 28, 255, 255}, 27},
    {{0xff, 0xff, 0xff, 0x83, 0x83, 0x8f, 0xcf, 0xff}, {29, 44, 45, 255}, {28, 34, 38, 255}, 52},
    {{0xff, 0xcf, 0xe7, 0xe7, 0xc7, 0xc3, 0xe3, 0xff}, {35, 36, 255, 255}, {12, 20, 255, 255}, 12},
    {{0xff, 0xff, 0xff, 0x3f, 0x03, 0xc3, 0xe3, 0xff}, {35, 43, 44, 255}, {37, 38, 39, 255}, 34},
    {{0xff, 0xff, 0xcf, 0x87, 0x83, 0xc3, 0xc3, 0xff}, {28, 29, 45, 255}, {35, 43, 50, 255}, 20},
    {{0xc1, 0xe1, 0xc1, 0xc7, 0xff, 0xff, 0xff, 0xff}, {11, 18, 19, 255}, {21, 28, 29, 255}, 1},
    {{0xff, 0xff, 0xc7, 0xc7, 0xc7, 0x8f, 0x8f, 0xff}, {28, 44, 45, 255}, {35, 53, 54, 255}, 46},
    {{0xff, 0xff, 0xff, 0xc3, 0xc1, 0x81, 0x89, 0xff}, {36, 37, 44, 255}, {26, 27, 33, 255}, 26},
    {{0xff, 0xcf, 0xcf, 0xc3, 0xc1, 0xe1, 0xff, 0xff}, {27, 28, 34, 255}, {21, 29, 41, 255}, 12},
    {{0xff, 0xc7, 0xc7, 0x87, 0x87, 0x87, 0xff, 0xff}, {20, 28, 29, 35}, {11, 43, 44, 46}, 30},
    {{0xff, 0xf3, 0xf1, 0xe1, 0xe1, 0x87, 0xc7, 0xff}, {27, 34, 35, 255}, {17, 44, 46, 255}, 28},
    {{0xff, 0x8f, 0x8f, 0x8f, 0x8f, 0x87, 0x87, 0xff}, {20, 36, 44, 45}, {22, 29, 51, 54}, 12},
    {{0xff, 0xe1, 0xe1, 0xe7, 0xc1, 0xc1, 0xff, 0xff}, {20, 27, 36, 255}, {9, 33, 45, 255}, 9},
    {{0xff, 0xbf, 0x8f, 0x87, 0x8f, 0xc3, 0xc3, 0xff}, {28, 36, 44, 45}, {27, 30, 38, 50}, 42},
    {{0xff, 0xe3, 0xe0, 0xe1, 0xc0, 0xc8, 0xc6, 0xff}, {28, 34, 36, 44}, {10, 18, 41, 48}, 37},
    {{0xff, 0xf1, 0x81, 0xa3, 0x83, 0x83, 0x83, 0xff}, {19, 21, 26, 42}, {9, 36, 38, 54}, 20},
};

/* The cell next to another one, or 255 at the edge or in a wall. 0 up, 1 right, 2 down, 3 left. */
NOINLINE u32 next_cell(struct game *g, u32 cell, u32 way)
{
    u32 x = cell & 7, y = cell >> 3;

    if (way & 1)
        x += 2 - way;
    else
        y += way - 1;
    if (x > 7 || y > 7 || levels[g->level].walls[y] >> x & 1)
        return 255;
    return y << 3 | x;
}

/* Number of the value in a list of 4, or 4. */
NOINLINE u32 find(const u8 *list, u32 value)
{
    u32 i;

    for (i = 0; i < 4 && list[i] != value; i++)
        ;
    return i;
}

NOINLINE void draw_cell(struct game *g, u32 cell)
{
    u32 x = LEFT + TILE + (cell & 7) * TILE, y = TOP + TILE + (cell >> 3) * TILE;
    u32 goal = find(levels[g->level].goal, cell) < 4;

    fill(x, y, TILE, TILE, BLACK);
    if (find(g->box, cell) < 4)
        fill(x + 1, y + 1, TILE - 2, TILE - 2, goal ? 0x07e0 : 0xfc00);
    else if (cell == g->player)
        fill(x + 2, y + 2, TILE - 4, TILE - 4, 0x07ff);
    if (goal)
        fill(x + 4, y + 4, 4, 4, 0xf800);
}

NOINLINE void draw_all(struct game *g)
{
    u32 x, y;

    draw_top(1);
    draw_number(g->level + 1, 118, 2);
    fill(LEFT, TOP, 10 * TILE, 10 * TILE, GREY);
    for (y = 0; y < 8; y++)
        for (x = 0; x < 8; x++)
            if (!(levels[g->level].walls[y] >> x & 1))
                draw_cell(g, y << 3 | x);
    if (g->paused || g->solved)
        draw_message(g->paused ? 0 : 2, 128);
}

NOINLINE void start_level(struct game *g, u32 level)
{
    u8 *p = (u8 *)g;
    u32 i;

    for (i = 0; i < sizeof(*g); i++)
        p[i] = 0;
    g->level = level;
    for (i = 0; i < 4; i++)
        g->box[i] = levels[level].box[i];
    g->player = levels[level].player;
    draw_all(g);
}

NOINLINE void new_game(struct game *g)
{
    start_level(g, 0);
}

NOINLINE void take_back(struct game *g)
{
    u32 move, way, from = g->player, ahead;

    if (!g->moves)
        return;
    g->moves--;
    g->last = (g->last + MOVES - 1) % MOVES;
    move = g->move[g->last];
    way = move & 3;
    ahead = next_cell(g, from, way);
    g->player = next_cell(g, from, way ^ 2);
    if (move & 4) {
        g->box[find(g->box, ahead)] = from;
        draw_cell(g, ahead);
    }
    draw_cell(g, from);
    draw_cell(g, g->player);
}

NOINLINE void press(struct game *g, u32 key, u32 action)
{
    u32 way = key == KEY_UP ? 0 : key == KEY_NEXT ? 1 : key == KEY_DOWN ? 2 : 3;
    u32 from = g->player, to, ahead, box, i;

    if (g->solved)
        return;
    if (key == KEY_ENTER) {
        if (action & PRESSED)
            take_back(g);
        else if (g->moves)
            start_level(g, g->level);
        return;
    }
    to = next_cell(g, from, way);
    if (to == 255)
        return;
    box = find(g->box, to);
    if (box < 4) {
        ahead = next_cell(g, to, way);
        if (ahead == 255 || find(g->box, ahead) < 4)
            return;
        g->box[box] = ahead;
        draw_cell(g, ahead);
        way += 4;
    }
    g->player = to;
    draw_cell(g, from);
    draw_cell(g, to);
    g->move[g->last] = way;
    g->last = (g->last + 1) % MOVES;
    if (g->moves < MOVES)
        g->moves++;
    for (i = 0; i < 4; i++)
        if (find(levels[g->level].goal, g->box[i]) == 4)
            return;
    g->solved = 1;
    g->score = g->level + 1;
    g->last_step = CLOCK();
    end_game(g, SAVE_PUSHER);
}

NOINLINE u32 step_time(struct game *g)
{
    return g->solved ? SOLVED_TIME : ~0u;
}

NOINLINE void step(struct game *g)
{
    start_level(g, (g->level + 1) % LEVELS);
}

#include "loop.h"

u32 pusher(void)
{
    struct game g;

    return run(&g, SAVE_PUSHER);
}
