/* Menu of games, texts and saved games (bank 0x400dfe00). */
#include "common.h"

static const u16 glyphs[36] = {     /* 3x5 bitmaps, one octal digit per row, top row first */
    075557, 026227, 071747, 071717, 055711, 074717, 074757, 071111, 075757, 075717,     /* 0-9 */
    025755, 065656, 034443, 065556, 074647, 074644, 034553, 055755, 072227, 011152,     /* A-J */
    055655, 044447, 057755, 065555, 025552, 065644, 025563, 065655, 034216, 072222,     /* K-T */
    055557, 055552, 055775, 055255, 055222, 071247,                                     /* U-Z */
};

NOINLINE void draw_glyph(u32 glyph, u32 x, u32 y, u32 size, u32 color)
{
    u32 bits = glyphs[glyph], i;

    for (i = 0; i < 15; i++)
        if (bits & 0x4000u >> i)
            fill(x + i % 3 * size, y + i / 3 * size, size, size, color);
}

/* Digits, capital letters and spaces, a little closer than the digits: 6 letters fit in the panel of Blocks. */
NOINLINE void draw_text(const char *text, u32 x, u32 y, u32 color)
{
    for (; *text; text++, x += 7)
        if (*text != ' ')
            draw_glyph(*text <= '9' ? *text - '0' : *text - 'A' + 10, x, y, 2, color);
}

/* Up to 5 digits; x is where the last one goes. */
void draw_number(u32 value, u32 x, u32 y)
{
    fill(x - 32, y, 38, 10, BLACK);
    do {
        draw_glyph(value % 10, x, y, 2, WHITE);
        value /= 10;
        x -= 8;
    } while (value);
}

/* Around a point. More than 4 digits are small. */
void draw_centered(u32 value, u32 x, u32 y, u32 color)
{
    u32 size = value < 10000 ? 2 : 1, pitch = 3 * size + 1, n = 1, rest;

    for (rest = value; rest >= 10; rest /= 10)
        n++;
    x += n * pitch / 2;
    for (; n; n--, value /= 10) {
        x -= pitch;
        draw_glyph(value % 10, x, y - 5 * size / 2, size, color);
    }
}

/* A bar across the board. */
void draw_message(u32 message, u32 width)
{
    fill(0, 72, width, 16, WHITE);
    if (message == 1)
        draw_text("GAME OVER", (width - 62) / 2, 75, BLACK);
    else if (message)
        draw_text("SOLVED", (width - 41) / 2, 75, BLACK);
    else
        draw_text("PAUSE", (width - 34) / 2, 75, BLACK);
}

/* An empty screen with a line for a number. */
void draw_top(u32 level)
{
    fill(0, 0, 128, 160, BLACK);
    fill(0, 14, 128, 1, GREY);
    draw_text(level ? "LEVEL" : "SCORE", 4, 2, GREY);
}

#define PANEL       80              /* at the right of the board of Blocks */

void draw_blocks_frame(void)
{
    fill(0, 0, 128, 160, BLACK);
    fill(PANEL, 0, 1, 160, GREY);
    draw_text("SCORE", PANEL + 4, 40, GREY);
    draw_text("LEVEL", PANEL + 4, 70, GREY);
    draw_text("LINES", PANEL + 4, 100, GREY);
    draw_text("FOURS", PANEL + 4, 130, GREY);
}

/* The next piece and the numbers under the texts of the frame: the score and the three u16 after it. */
void draw_blocks_panel(const void *game, u32 next_shape, u32 next_color)
{
    const u16 *values = (const u16 *)game + 1;
    u32 i;

    fill(PANEL + 8, 8, 4 * CELL, 3 * CELL, BLACK);
    for (i = 0; i < 12; i++)
        if (next_shape & 0x8000u >> i)
            fill(PANEL + 8 + (i & 3) * CELL, 8 + (i >> 2) * CELL, CELL - 1, CELL - 1, next_color);
    draw_number(*(const u32 *)game, PANEL + 37, 52);
    for (i = 1; i < 4; i++)
        draw_number(values[i], PANEL + 37, 52 + i * 30);
}

/* Change the first value when the struct of a game changes, so that nothing saved before is taken for it. */
NOINLINE u32 checksum(const u8 *p, u32 size)
{
    u32 sum = 0x54455432;

    while (size--)
        sum = sum * 31 + *p++;
    return sum;
}

/* Return 1 if there is a game to go on with. */
u32 load_game(void *game, u32 size, u32 address)
{
    u32 *check = (u32 *)((u8 *)game + size - 4);

    VM_READ(game, address, size);
    return *check == checksum(game, size - 4);
}

NOINLINE void store(void *data, u32 size, u32 address, u32 over)
{
    u32 *check = (u32 *)((u8 *)data + size - 4);

    *check = checksum(data, size - 4) ^ over;
    VM_WRITE(data, address);
}

NOINLINE void load_records(struct records *r)
{
    u32 i;

    if (!load_game(r, sizeof(*r), SAVE_RECORDS))
        for (i = 0; i < GAMES; i++)
            r->best[i] = 0;
}

/* Write only a better score, to spare the flash. */
NOINLINE void save_record(const void *game, u32 address)
{
    struct records r;
    u32 score = *(const u32 *)game, *best = &r.best[(address - SAVE_BLOCKS) / 0x200];

    load_records(&r);
    if (score <= *best)
        return;
    *best = score;
    store(&r, sizeof(r), SAVE_RECORDS, 0);
}

/* A finished game is saved as a wrong one, so the next time starts a new game. */
void save_game(void *game, u32 size, u32 address, u32 over)
{
    store(game, size, address, over);
    save_record(game, address);
}

void end_game(const void *game, u32 address)
{
    draw_message(address == SAVE_PUSHER ? 2 : 1, address == SAVE_BLOCKS ? PANEL : 128);
    save_record(game, address);
}

static const char names[GAMES][9] = {"BLOCKS", "SNAKE", "2048", "PUSHER", "BREAKER"};

NOINLINE u32 play(u32 game)
{
    switch (game) {
    case 0:
        return blocks();
    case 1:
        return snake();
    case 2:
        return game_2048();
    case 3:
        return pusher();
    }
    return breaker();
}

/* Each game with its record, if there is one. */
NOINLINE void draw_menu(u32 selected)
{
    struct records r;
    u32 i, color;

    load_records(&r);
    fill(0, 0, 128, 160, BLACK);
    draw_text("GAMES", 47, 12, GREY);
    for (i = 0; i < GAMES; i++) {
        if (i == selected)
            fill(8, 36 + i * 22, 112, 18, WHITE);
        color = i == selected ? BLACK : WHITE;
        draw_text(names[i], 12, 40 + i * 22, color);
        if (r.best[i])
            draw_centered(r.best[i], 100, 45 + i * 22, color);
    }
}

/* What the copy of tools.ap runs in place of its menu. */
u32 games(void)
{
    struct key_msg key;
    u32 selected = 0, result = RESULT_REDRAW;
    u8 paused;

    for (;;) {
        if (result == RESULT_REDRAW)
            draw_menu(selected);
        else if (result != RESULT_NULL)
            return result;
        WAIT_10MS();
        result = poll(&key, &paused);
        if (result != RESULT_NULL)
            continue;
        if (key.key == KEY_RETURN) {
            if (key.action == RELEASED)
                return RESULT_MAIN;
        } else if (key.key == KEY_ENTER) {
            if (key.action & PRESSED) {
                result = play(selected);
                if (result == RESULT_MAIN)
                    result = RESULT_REDRAW;
            }
        } else if (key.key && key.action & (PRESSED | HELD)) {
            selected = (selected + (key.key == KEY_UP || key.key == KEY_PREV ? GAMES - 1 : 1)) % GAMES;
            result = RESULT_REDRAW;
        }
    }
}
