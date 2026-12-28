/*
 * Plays ../games/2048.c with a simulated player. Linked with the other sources.
 * Usage: harness SEED [PICTURE.ppm]
 */
#include "../games/2048.c"
#include "games_system.h"

static const u8 codes[] = {KEY_UP, KEY_NEXT, KEY_DOWN, KEY_PREV};

static void set(struct game *g, const char *cells)
{
    memset(g, 0, sizeof(*g));
    for (int i = 0; i < 16; i++)
        g->cells[i] = cells[i] - '0';
    g->new_cell = 99;
}

/* The board after a move, without the tile that it adds. */
static void test_moves(void)
{
    static const struct { const char *before; u8 key; const char *after; u32 score; } cases[] = {
        {"1111000000000000", KEY_PREV, "2200000000000000", 8},      /* two pairs, not one of four */
        {"1111000000000000", KEY_NEXT, "0022000000000000", 8},
        {"0111000000000000", KEY_PREV, "2100000000000000", 4},      /* the first ones that meet */
        {"0111000000000000", KEY_NEXT, "0012000000000000", 4},
        {"1120000000000000", KEY_PREV, "2200000000000000", 4},      /* a new tile does not join again */
        {"1000000010002000", KEY_UP, "2000200000000000", 4},
        {"1000000010002000", KEY_DOWN, "0000000020002000", 4},
        {"1010203040103020", KEY_PREV, "1100230041003200", 0},
    };

    for (u32 i = 0; i < sizeof(cases) / sizeof(*cases); i++) {
        struct game g, want;
        int extra = 0;

        set(&g, cases[i].before);
        set(&want, cases[i].after);
        press(&g, cases[i].key, HELD);
        CHECK_THAT(!g.score);
        press(&g, cases[i].key, PRESSED);
        if (i == 7)                                 /* the pair of ones in the first row does join */
            want.cells[0] = 2, want.cells[1] = 0, want.score = 4;
        for (int k = 0; k < 16; k++)
            if (g.cells[k] != want.cells[k]) {
                CHECK_THAT(k == g.new_cell && !want.cells[k] && (g.cells[k] == 1 || g.cells[k] == 2));
                extra++;
            }
        CHECK_THAT(extra == 1 && g.score == (i == 7 ? 4 : cases[i].score));
    }
}

/* A key that moves nothing adds nothing. The game ends when no key can move. */
static void test_end(void)
{
    struct game g, before;

    set(&g, "1200340000000000");
    before = g;
    press(&g, KEY_PREV, PRESSED);
    press(&g, KEY_UP, PRESSED);
    press(&g, KEY_ENTER, PRESSED);
    CHECK_THAT(!memcmp(&g, &before, sizeof(g)));
    set(&g, "1212212112122121");
    CHECK_THAT(stuck(&g));
    set(&g, "1212212112122122");
    CHECK_THAT(!stuck(&g));
    set(&g, "3434434334340535");
    press(&g, KEY_PREV, PRESSED);                   /* the new tile fills the last cell */
    CHECK_THAT(g.over && !g.score && screen[73][0] == WHITE);
}

static void test_play(void)
{
    struct game g;
    u32 games = 0, best = 0;

    new_game(&g);
    for (int i = 0; i < 40000; i++) {
        u32 sum = 0;

        handle_key(&g, codes[test_random() % 8 ? test_random() % 2 : test_random() % 4], PRESSED);
        for (int k = 0; k < 16; k++) {
            sum += g.cells[k] ? 1 << g.cells[k] : 0;
            if (g.cells[k] > best)
                best = g.cells[k];
        }
        CHECK_THAT(sum >= 4 && g.over == stuck(&g));
        check_screen(&g);
        if (g.over) {
            games++;
            handle_key(&g, KEY_ENTER, PRESSED);
            CHECK_THAT(!g.over && !g.score);
        }
    }
    CHECK_THAT(games > 5 && best >= 7);
    printf("games %u, best %u\n", games, 1 << best);
    /* Every tile fits in its place. */
    for (int k = 0; k < 16; k++)
        g.cells[k] = k + 2;
    draw_all(&g);
}

int main(int argc, char **argv)
{
    rng = atoi(argv[1]);
    limit = ~0u;
    test_moves();
    test_end();
    test_play();
    quiet = 1;
    limit = waits + 20;
    CHECK_THAT(game_2048() == RESULT_MAIN);
    if (argc > 2) {
        struct game g;

        set(&g, "3100531087219<43");
        g.new_cell = 1;
        g.score = 17420;
        draw_all(&g);
        picture(argv[2]);
    }
    return 0;
}
