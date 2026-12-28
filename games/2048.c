/* 2048 (bank 0x402dfe00). The arrows slide the tiles; two equal ones that meet become one. */
#include "common.h"

#define TOP         24              /* the score is above the board */
#define TILE        32

struct game {
    u32 score;
    u8 cells[16];                   /* the tile is 1 << value, 0 = empty */
    u32 last_step;                  /* unused: nothing happens until a key is pressed */
    u8 new_cell;                    /* the last tile added has a white edge */
    u8 over, paused, unused;
    u32 check;
};

static const u16 colors[18] = {
    0x2104, 0xef3b, 0xe6f8, 0xeb8d, 0xeaea, 0xe267, 0xe1a4, 0xe66d, 0xe64b, 0xe629, 0xe5e6, 0xe5c4,
    0x05ed, 0x04df, 0x829f, 0xc01f, 0xf810, 0x8000,
};
/* For each arrow, the first cell of the first line, the way to the next line and along the line. */
static const s8 lines[4][3] = {{0, 1, 4}, {3, 4, -1}, {12, 1, -4}, {0, 4, 1}};

NOINLINE void draw_tile(struct game *g, u32 cell)
{
    u32 value = g->cells[cell], x = (cell & 3) * TILE + 1, y = TOP + (cell >> 2) * TILE + 1;

    fill(x, y, TILE - 2, TILE - 2, cell == g->new_cell ? WHITE : colors[value]);
    if (cell == g->new_cell)
        fill(x + 2, y + 2, TILE - 6, TILE - 6, colors[value]);
    if (value)
        /* Black on the light tiles: 2, 4 and the yellow ones, 128 to 2048. */
        draw_centered(1u << value, x + TILE / 2 - 1, y + TILE / 2 - 1, 0xf86 >> value & 1 ? BLACK : WHITE);
}

NOINLINE void draw_all(struct game *g)
{
    u32 i;

    draw_top(0);
    draw_number(g->score, 118, 2);
    for (i = 0; i < 16; i++)
        draw_tile(g, i);
    if (g->over || g->paused)
        draw_message(g->over, 128);
}

/* There must be an empty cell. */
NOINLINE void add_tile(struct game *g)
{
    u32 empty = 0, i, n;

    for (i = 0; i < 16; i++)
        empty += !g->cells[i];
    n = RANDOM() % empty;
    for (i = 0; g->cells[i] || n--; i++)
        ;
    g->cells[i] = RANDOM() % 10 ? 1 : 2;
    g->new_cell = i;
}

/* No empty cell and no equal neighbours. */
NOINLINE u32 stuck(struct game *g)
{
    u32 i;

    for (i = 0; i < 16; i++)
        if (!g->cells[i] || ((i & 3) < 3 && g->cells[i] == g->cells[i + 1])
            || (i < 12 && g->cells[i] == g->cells[i + 4]))
            return 0;
    return 1;
}

NOINLINE void new_game(struct game *g)
{
    u8 *p = (u8 *)g;
    u32 i;

    for (i = 0; i < sizeof(*g); i++)
        p[i] = 0;
    add_tile(g);
    add_tile(g);
    draw_all(g);
}

/* Slide one line towards its first cell. Tiles made in this move do not join again. */
NOINLINE void slide(struct game *g, int cell, int along)
{
    u8 out[4];
    u32 i, value, n = 0, joined = 1;

    for (i = 0; i < 4; i++) {
        value = g->cells[cell + (int)i * along];
        if (!value)
            continue;
        if (!joined && out[n - 1] == value) {
            out[n - 1]++;
            g->score += 2u << value;
            joined = 1;
        } else {
            out[n++] = value;
            joined = 0;
        }
    }
    for (i = 0; i < 4; i++)
        g->cells[cell + (int)i * along] = i < n ? out[i] : 0;
}

NOINLINE void press(struct game *g, u32 key, u32 action)
{
    const s8 *line = lines[key == KEY_UP ? 0 : key == KEY_NEXT ? 1 : key == KEY_DOWN ? 2 : 3];
    u8 before[16];
    u32 i, marked = g->new_cell, moved = 0;

    if (key == KEY_ENTER || !(action & PRESSED))
        return;
    for (i = 0; i < 16; i++)
        before[i] = g->cells[i];
    for (i = 0; i < 4; i++)
        slide(g, line[0] + (int)i * line[1], line[2]);
    for (i = 0; i < 16; i++)
        moved |= before[i] ^ g->cells[i];
    if (!moved)
        return;
    add_tile(g);
    for (i = 0; i < 16; i++)
        if (before[i] != g->cells[i] || i == marked || i == g->new_cell)
            draw_tile(g, i);
    draw_number(g->score, 118, 2);
    if (stuck(g)) {
        g->over = 1;
        end_game(g, SAVE_2048);
    }
}

#define step_time(g)    (~0u)
#define step(g)         ((void)(g))
#include "loop.h"

u32 game_2048(void)
{
    struct game g;

    return run(&g, SAVE_2048);
}
