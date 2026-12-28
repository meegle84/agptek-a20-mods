/* Blocks (bank 0x4009fe00). The texts and the side panel are drawn by common.c, in the next bank. */
#include "common.h"

#define WIDTH       10
#define HEIGHT      20              /* the board takes the 160 rows of the screen */
#define EMPTY       0
#define SHADOW      8               /* colour of the place where the piece would land */
#define LAND_TIME   500             /* least milliseconds to move a piece that has landed */
#define MAX_SLIDES  15

struct game {
    u32 score;                      /* this and the next three, in the order of the panel */
    u16 level, lines;
    u16 fours;                      /* times that 4 lines went at once */
    u8 board[HEIGHT][WIDTH / 2];    /* one colour per nibble, 0 = empty */
    u8 shown[HEIGHT][WIDTH / 2];    /* what the screen has, with the piece and its shadow */
    u32 last_step;
    u8 bag;                         /* pieces already dealt from the current bag of 7 */
    u8 piece, next, turn;
    s8 x, y;
    u8 slides;                      /* times that moving a landed piece gave it more time */
    u8 over, paused;
    u32 check;
};

/* Each turn is 4 rows of 4 bits, top row in the high nibble. */
static const u16 shapes[7][4] = {
    {0x0f00, 0x2222, 0x00f0, 0x4444},   /* I */
    {0x6600, 0x6600, 0x6600, 0x6600},   /* O */
    {0x4e00, 0x4640, 0x0e40, 0x4c40},   /* T */
    {0x6c00, 0x4620, 0x06c0, 0x8c40},   /* S */
    {0xc600, 0x2640, 0x0c60, 0x4c80},   /* Z */
    {0x8e00, 0x6440, 0x0e20, 0x44c0},   /* J */
    {0x2e00, 0x4460, 0x0e80, 0xc440},   /* L */
};
static const u16 colors[9] = {BLACK, 0x07ff, 0xffe0, 0xa81f, 0x07e0, 0xf800, 0x041f, 0xfc00, 0x52aa};
static const u8 points[5] = {0, 1, 3, 5, 8};

NOINLINE u32 get_cell(u8 (*cells)[WIDTH / 2], int x, int y)
{
    return cells[y][x >> 1] >> ((x & 1) * 4) & 15;
}

NOINLINE void set_cell(u8 (*cells)[WIDTH / 2], int x, int y, u32 value)
{
    u8 *p = &cells[y][x >> 1];
    u32 shift = (x & 1) * 4;

    *p = (*p & ~(15 << shift)) | value << shift;
}

/* Put a value in the four cells of the piece, or return 1 if CHECK finds one blocked. */
#define CHECK 0xff
NOINLINE u32 piece_cells(struct game *g, int x, int y, u32 turn, u32 value)
{
    u32 bits = shapes[g->piece][turn & 3], i;

    for (i = 0; i < 16; i++) {
        int cx = x + (int)(i & 3), cy = y + (int)(i >> 2);

        if (!(bits & 0x8000u >> i))
            continue;
        if (value != CHECK)
            set_cell(g->board, cx, cy, value);
        else if (cx < 0 || cx >= WIDTH || cy >= HEIGHT || get_cell(g->board, cx, cy))
            return 1;
    }
    return 0;
}

NOINLINE u32 landed(struct game *g)
{
    return piece_cells(g, g->x, g->y + 1, g->turn, CHECK);
}

/* Draw the cells that changed. The piece and its shadow are on the board only meanwhile. */
NOINLINE void draw_board(struct game *g)
{
    int x, y, floor = g->y;

    if (!g->over) {
        while (!piece_cells(g, g->x, floor + 1, g->turn, CHECK))
            floor++;
        piece_cells(g, g->x, floor, g->turn, SHADOW);
        piece_cells(g, g->x, g->y, g->turn, g->piece + 1);
    }
    for (y = 0; y < HEIGHT; y++)
        for (x = 0; x < WIDTH; x++) {
            u32 value = get_cell(g->board, x, y);

            if (value == get_cell(g->shown, x, y))
                continue;
            set_cell(g->shown, x, y, value);
            /* A cell keeps a dark edge at the right and the bottom. */
            fill(x * CELL, y * CELL, CELL - 1, CELL - 1, colors[value]);
        }
    if (!g->over) {
        piece_cells(g, g->x, floor, g->turn, EMPTY);
        piece_cells(g, g->x, g->y, g->turn, EMPTY);
    }
}

NOINLINE void show_panel(struct game *g)
{
    draw_blocks_panel(g, shapes[g->next][0], colors[g->next + 1]);
}

NOINLINE void draw_all(struct game *g)
{
    int x, y;

    draw_blocks_frame();
    for (y = 0; y < HEIGHT; y++)
        for (x = 0; x < WIDTH / 2; x++)
            g->shown[y][x] = 0;
    draw_board(g);
    show_panel(g);
    if (g->over || g->paused)
        draw_message(g->over, WIDTH * CELL);
}

/* Every group of 7 pieces holds each one once. */
NOINLINE u32 deal(struct game *g)
{
    u32 n;

    if (g->bag == 0x7f)
        g->bag = 0;
    n = RANDOM() % 7;
    while (g->bag >> n & 1)
        n = n == 6 ? 0 : n + 1;
    g->bag |= 1 << n;
    return n;
}

NOINLINE void new_piece(struct game *g)
{
    g->piece = g->next;
    g->next = deal(g);
    g->turn = 0;
    g->x = 3;
    g->y = 0;
    g->slides = 0;
    g->last_step = CLOCK();
    g->over = piece_cells(g, 3, 0, 0, CHECK);
}

NOINLINE void new_game(struct game *g)
{
    u8 *p = (u8 *)g;
    u32 i;

    for (i = 0; i < sizeof(*g); i++)
        p[i] = 0;
    g->level = 1;
    g->next = deal(g);
    new_piece(g);
    draw_all(g);
}

NOINLINE u32 remove_lines(struct game *g)
{
    int x, y, to = HEIGHT - 1;

    for (y = HEIGHT - 1; y >= 0; y--) {
        for (x = 0; x < WIDTH && get_cell(g->board, x, y); x++)
            ;
        if (x == WIDTH)
            continue;
        for (x = 0; x < WIDTH / 2; x++)
            g->board[to][x] = g->board[y][x];
        to--;
    }
    for (y = to; y >= 0; y--)
        for (x = 0; x < WIDTH / 2; x++)
            g->board[y][x] = 0;
    return to + 1;
}

NOINLINE void land(struct game *g)
{
    u32 n;

    piece_cells(g, g->x, g->y, g->turn, g->piece + 1);
    n = remove_lines(g);
    g->lines += n;
    g->fours += n == 4;
    g->level = g->lines / 10 + 1;
    g->score += points[n] * g->level;
    new_piece(g);
    draw_board(g);
    show_panel(g);
    if (g->over)
        end_game(g, SAVE_BLOCKS);
}

/* Move the piece if it fits there. */
NOINLINE u32 move(struct game *g, int dx, int dy, u32 dturn)
{
    int x = g->x + dx, y = g->y + dy;
    u32 turn = g->turn + dturn;

    if (piece_cells(g, x, y, turn, CHECK))
        return 0;
    g->x = x;
    g->y = y;
    g->turn = turn;
    draw_board(g);
    return 1;
}

NOINLINE void step(struct game *g)
{
    g->last_step = CLOCK();
    if (!move(g, 0, 1, 0))
        land(g);
}

NOINLINE void press(struct game *g, u32 key, u32 action)
{
    u32 moved = 0;

    if (key == KEY_ENTER) {
        if (action & PRESSED) {
            while (!landed(g))
                g->y++;
            land(g);
        }
        return;
    }
    if (key == KEY_DOWN)
        step(g);
    else if (key != KEY_UP)
        moved = move(g, key == KEY_PREV ? -1 : 1, 0, 0);
    else if (action & PRESSED)
        /* Turn, or turn one column away from the wall or the block that is in the way. */
        moved = move(g, 0, 0, 1) || move(g, -1, 0, 1) || move(g, 1, 0, 1);
    if (moved && g->slides < MAX_SLIDES && landed(g)) {
        g->slides++;
        g->last_step = CLOCK();
    }
}

/* Milliseconds before the piece goes down, or stays where it landed. */
NOINLINE u32 step_time(struct game *g)
{
    u32 time = g->level < 10 ? 880 - g->level * 80 : 80;

    return time < LAND_TIME && landed(g) ? LAND_TIME : time;
}

#include "loop.h"

u32 blocks(void)
{
    struct game g;

    return run(&g, SAVE_BLOCKS);
}
