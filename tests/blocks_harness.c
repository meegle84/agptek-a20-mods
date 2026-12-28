/*
 * Plays ../games/blocks.c, and the menu of games, with a simulated player. Linked with the other sources.
 * Usage: harness SEED [PICTURE.ppm [paused|menu]]   the tests, on the C code
 *        harness trace GAME SEED STEPS         one random session; prints a sum of all that was drawn
 */
#include "../games/blocks.c"
#include "games_system.h"

static void test_shapes(void)
{
    for (int p = 0; p < 7; p++)
        for (int t = 0; t < 4; t++) {
            CHECK_THAT(__builtin_popcount(shapes[p][t]) == 4);
            for (int q = 0; q < p; q++)
                CHECK_THAT(shapes[p][t] != shapes[q][t]);
        }
}

static void test_deal(void)
{
    struct game g = {0};

    for (int i = 0; i < 1000; i++) {
        u32 seen = 0;
        for (int k = 0; k < 7; k++)
            seen |= 1 << deal(&g);
        CHECK_THAT(seen == 0x7f);
    }
}

static void test_lines(void)
{
    for (int round = 0; round < 2000; round++) {
        struct game g = {0};
        u8 want[HEIGHT][WIDTH] = {{0}}, model[HEIGHT][WIDTH];
        int full = 0, to = HEIGHT - 1;

        for (int y = 0; y < HEIGHT; y++) {
            int fill_row = full < 4 && test_random() % 5 == 0;
            for (int x = 0; x < WIDTH; x++)
                model[y][x] = fill_row ? 1 + test_random() % 7 : test_random() % 8;
            if (!fill_row)
                model[y][test_random() % WIDTH] = 0;
            full += fill_row;
            for (int x = 0; x < WIDTH; x++)
                set_cell(g.board, x, y, model[y][x]);
        }
        for (int y = HEIGHT - 1; y >= 0; y--)
            if (memchr(model[y], 0, WIDTH))
                memcpy(want[to--], model[y], WIDTH);
        CHECK_THAT(remove_lines(&g) == (u32)full);
        for (int y = 0; y < HEIGHT; y++)
            for (int x = 0; x < WIDTH; x++)
                CHECK_THAT(get_cell(g.board, x, y) == want[y][x]);
    }
}

/* Random play: the screen stays right, games end, and a finished game starts again. */
static void test_play(void)
{
    struct game g;
    int games = 0, cleared = 0;

    new_game(&g);
    for (int i = 0; i < 60000; i++) {
        struct key_msg m;
        u32 lines = g.lines;

        if (test_key(&m))
            CHECK_THAT(!handle_key(&g, m.key, m.action));
        if (!g.over && i % 20 == 0)
            step(&g);
        cleared += g.lines > lines;
        now += 10;
        if (i % 16 == 0)
            check_screen(&g);
        if (g.over) {
            games++;
            CHECK_THAT(!handle_key(&g, KEY_NEXT, PRESSED) && g.over);
            CHECK_THAT(!handle_key(&g, KEY_ENTER, PRESSED) && !g.over && !g.lines && !g.score);
        }
    }
    CHECK_THAT(games > 10);
    printf("games %d, line clears %d\n", games, cleared);
}

/* A row with one gap: the I piece fills it, the row goes and the score counts it. */
static void test_score(void)
{
    struct game g;

    new_game(&g);
    for (int x = 0; x < WIDTH; x++)
        if (x != 5)
            set_cell(g.board, x, HEIGHT - 1, 3);
    g.piece = 0;
    g.turn = 1;                                     /* a column at x + 2 */
    g.x = 3;
    g.y = 0;
    draw_all(&g);
    press(&g, KEY_ENTER, PRESSED);
    CHECK_THAT(g.lines == 1 && g.score == 1);
    CHECK_THAT(get_cell(g.board, 5, HEIGHT - 1) == 1 && get_cell(g.board, 4, HEIGHT - 1) == 0);
    check_screen(&g);
}

/* Four lines at once count as a blocks, fewer do not. */
static void test_fours(void)
{
    for (int rows = 3; rows <= 4; rows++) {
        struct game g;

        new_game(&g);
        for (int y = HEIGHT - rows; y < HEIGHT; y++)
            for (int x = 0; x < WIDTH; x++)
                if (x != 5)
                    set_cell(g.board, x, y, 3);
        g.piece = 0;
        g.turn = 1;
        press(&g, KEY_ENTER, PRESSED);
        CHECK_THAT(g.lines == rows && g.fours == (rows == 4) && g.score == points[rows]);
        check_screen(&g);
    }
}

/* The shadow is where the piece lands, and never hides the piece or a block. */
static void test_shadow(void)
{
    struct game g;

    new_game(&g);
    g.piece = 1;                                    /* the square, at x + 1 and x + 2 */
    draw_all(&g);
    CHECK_THAT(screen[0][4 * CELL] == colors[2] && screen[(HEIGHT - 1) * CELL][4 * CELL] == colors[SHADOW]);
    CHECK_THAT(move(&g, 1, 0, 0) && screen[(HEIGHT - 1) * CELL][4 * CELL] == BLACK);
    CHECK_THAT(screen[(HEIGHT - 1) * CELL][6 * CELL] == colors[SHADOW]);
    while (!landed(&g))
        CHECK_THAT(move(&g, 0, 1, 0));
    CHECK_THAT(screen[(HEIGHT - 1) * CELL][6 * CELL] == colors[2]);
    for (int y = 0; y < HEIGHT; y++)
        for (int x = 0; x < WIDTH; x++)
            CHECK_THAT(get_cell(g.board, x, y) == EMPTY);
}

/* A landed piece can still move for a while, but not for ever. */
static void test_landing(void)
{
    struct game g;
    int i;

    new_game(&g);
    g.level = 10;                                   /* the fastest level */
    g.piece = 1;
    CHECK_THAT(step_time(&g) == 80);
    while (!landed(&g))
        g.y++;
    CHECK_THAT(step_time(&g) == LAND_TIME);
    for (i = 0; i < MAX_SLIDES; i++) {
        now += 100;
        press(&g, i & 1 ? KEY_PREV : KEY_NEXT, PRESSED);
        CHECK_THAT(g.last_step == now);
    }
    now += 100;
    press(&g, KEY_PREV, PRESSED);
    CHECK_THAT(g.last_step == now - 100);
    step(&g);
    CHECK_THAT(g.slides == 0 && g.y == 0);
}

static void test_pause(void)
{
    struct game g;
    u32 clock;

    new_game(&g);
    g.paused = 1;
    draw_all(&g);
    CHECK_THAT(screen[73][0] == WHITE);
    now += 5000;
    CHECK_THAT(!handle_key(&g, KEY_ENTER, RELEASED) && g.paused);
    CHECK_THAT(!handle_key(&g, KEY_ENTER, PRESSED) && !g.paused && g.y == 0 && g.last_step == now);
    CHECK_THAT(screen[73][0] == BLACK);
    check_screen(&g);

    /* Paused by the first press of the key, the game waits; the second one leaves. */
    memset(saved, 0, sizeof(saved));
    limit = waits;
    clock = now;
    CHECK_THAT(blocks() == RESULT_MAIN && now - clock == 10 && screen[73][0] == WHITE);
    limit = ~0u;
}

/* Leaving and coming back goes on with the same game, paused. A finished game is not kept. */
static void test_save(void)
{
    struct game g, back;

    memset(saved, 0xff, sizeof(saved));             /* never written */
    CHECK_THAT(!load_game(&back, sizeof(back), SAVE_BLOCKS));
    new_game(&g);
    for (int i = 0; i < 5; i++)
        press(&g, KEY_ENTER, PRESSED);
    g.score = 77;
    save_game(&g, sizeof(g), SAVE_BLOCKS, g.over);
    CHECK_THAT(load_game(&back, sizeof(back), SAVE_BLOCKS) && back.score == 77 && !memcmp(back.board, g.board, sizeof(g.board)));
    CHECK_THAT(back.piece == g.piece && back.next == g.next && back.x == g.x && back.y == g.y);
    limit = waits;                                  /* the game opens paused, so one press leaves it */
    CHECK_THAT(blocks() == RESULT_MAIN && screen[73][0] == WHITE);
    CHECK_THAT(load_game(&back, sizeof(back), SAVE_BLOCKS) && back.score == 77 && !memcmp(back.board, g.board, sizeof(g.board)));
    saved[0][3] ^= 1;
    CHECK_THAT(!load_game(&back, sizeof(back), SAVE_BLOCKS));
    g.over = 1;
    save_game(&g, sizeof(g), SAVE_BLOCKS, g.over);
    CHECK_THAT(!load_game(&back, sizeof(back), SAVE_BLOCKS));
    limit = ~0u;
}

/* The game leaves the screen black for the clock, and does not draw or go on under it. */
static void test_screen_saver(void)
{
    u32 before, end;

    for (u32 type = 0x104; type <= 0x105; type++) {
        memset(saved, 0, sizeof(saved));
        app_queue = type;
        before = fills;
        end = waits + 300;
        limit = end;
        quiet = 1;
        CHECK_THAT(blocks() == RESULT_MAIN && waits - end <= 1);
        CHECK_THAT(fills_after_message == fills && fills > before);
        for (int i = 0; i < 128 * 160; i++)
            CHECK_THAT(screen[i / 128][i % 128] == BLACK);
        CHECK_THAT(load_game(&(struct game){0}, sizeof(struct game), SAVE_BLOCKS));
    }
    quiet = 0;
    limit = ~0u;
}

static void test_exits(void)
{
    limit = waits + 3000;
    CHECK_THAT(blocks() == RESULT_MAIN);
    limit = ~0u;
    app_queue = 0x8015;                             /* the system asks the application to quit */
    CHECK_THAT(blocks() == 0x8015);
    quit_with = 0x8016;
    key_queue[keys++] = 0x0400 | 0x81;              /* a key the game does not use */
    CHECK_THAT(blocks() == 0x8016);
    quit_with = RESULT_REDRAW;                      /* a system box was drawn over the game */
    key_queue[keys++] = 0x0400 | 0x81;
    limit = waits + 2;
    CHECK_THAT(blocks() == RESULT_MAIN && redraws == 2);
    CHECK_THAT(screen[159][127] == BLACK && screen[0][WIDTH * CELL] == GREY);
}

/* Only a better score is a record, each game has its own, and the menu shows them. */
static void test_records(void)
{
    static const u32 addresses[GAMES] = {SAVE_BLOCKS, SAVE_SNAKE, SAVE_2048, SAVE_PUSHER, SAVE_BREAKER};
    static u16 before[160][128];
    struct records r;
    struct game g;
    u32 score;

    memset(saved, 0xff, sizeof(saved));             /* never written */
    new_game(&g);
    limit = waits;
    CHECK_THAT(games() == RESULT_MAIN);
    memcpy(before, screen, sizeof(screen));
    for (u32 i = 0; i < GAMES; i++) {
        score = 70000 + i;
        end_game(&score, addresses[i]);
        score = 5;
        end_game(&score, addresses[i]);
    }
    CHECK_THAT(load_game(&r, sizeof(r), SAVE_RECORDS));
    for (u32 i = 0; i < GAMES; i++)
        CHECK_THAT(r.best[i] == 70000 + i);
    CHECK_THAT(games() == RESULT_MAIN);
    for (int y = 0; y < 160; y++)                   /* the numbers do not touch the names or the edge */
        for (int x = 0; x < 128; x++)
            CHECK_THAT(screen[y][x] == before[y][x] || (x >= 80 && x < 120 && y >= 36));
    for (u32 i = 0; i < GAMES; i++)
        CHECK_THAT(memcmp(before[36 + i * 22], screen[36 + i * 22], 18 * sizeof(*screen)));

    /* A game left halfway counts, and so does one that ends, before the next one starts. */
    memset(saved, 0, sizeof(saved));
    g.score = 12;
    save_game(&g, sizeof(g), SAVE_BLOCKS, 0);
    CHECK_THAT(load_game(&r, sizeof(r), SAVE_RECORDS) && r.best[0] == 12 && !r.best[1]);
    while (!g.over)
        press(&g, KEY_ENTER, PRESSED);
    score = g.score;
    CHECK_THAT(score >= 12 && load_game(&r, sizeof(r), SAVE_RECORDS) && r.best[0] == score);
    limit = ~0u;
}

/* The menu opens each game, comes back to it, and leaves with its own key or when the system says so. */
static void test_menu(void)
{
    memset(saved, 0, sizeof(saved));
    limit = waits;                                  /* only the return key */
    CHECK_THAT(games() == RESULT_MAIN && screen[37][9] == WHITE && screen[59][9] == BLACK);
    CHECK_THAT(!saved[0][0] && !saved[1][0]);
    limit = waits + 40;
    quiet = 1;
    key_queue[keys++] = PRESSED | KEY_DOWN;
    CHECK_THAT(games() == RESULT_MAIN && screen[37][9] == BLACK && screen[59][9] == WHITE);
    for (int game = 0; game < GAMES; game++) {
        static const u8 none[512];

        memset(saved, 0, sizeof(saved));
        limit = waits + 40;
        key_queue[keys++] = PRESSED | KEY_ENTER;
        for (int i = 0; i < (game ? GAMES - game : 0); i++)
            key_queue[keys++] = PRESSED | KEY_UP;   /* from the first to the last, and up */
        CHECK_THAT(games() == RESULT_MAIN);
        for (int i = 0; i < GAMES; i++)
            CHECK_THAT(!memcmp(saved[i], none, 512) == (i != game));
    }
    quiet = 0;
    limit = ~0u;
    app_queue = 0x8015;
    CHECK_THAT(games() == 0x8015);
    app_queue = 0;
}

#ifdef CHIP
#include "games_chip_firmware.h"
#else
#define chip_games games
#endif

/* A random session that starts with one game. */
static void trace(u32 game, u32 seed, u32 steps)
{
    u32 result;

    rng = seed;
    limit = steps;
    pauses = 1;
    key_queue[keys++] = PRESSED | KEY_ENTER;
    while (game--)
        key_queue[keys++] = PRESSED | KEY_DOWN;
    result = chip_games();
    for (int y = 0; y < 160; y++)
        for (int x = 0; x < 128; x++)
            drawn = drawn * 31 + screen[y][x];
    printf("%x: %u waits, %u fills, sum %08x\n", result, waits, fills, drawn);
}

int main(int argc, char **argv)
{
    if (argc == 5 && !strcmp(argv[1], "trace")) {
        trace(atoi(argv[2]), atoi(argv[3]), atoi(argv[4]));
        return 0;
    }
    rng = atoi(argv[1]);
    test_shapes();
    test_deal();
    test_lines();
    limit = ~0u;
    test_play();
    test_score();
    test_fours();
    test_shadow();
    test_landing();
    test_pause();
    test_save();
    test_screen_saver();
    test_exits();
    test_records();
    test_menu();
    if (argc > 2) {
        struct game g;
        new_game(&g);
        for (int i = 0; i < 14; i++) {
            for (u32 n = test_random() % 6; n; n--)
                press(&g, i & 1 ? KEY_PREV : KEY_NEXT, PRESSED);
            press(&g, KEY_ENTER, PRESSED);
        }
        g.score = 137; g.lines = 24; g.level = 3; g.fours = 3;
        for (int i = 0; i < 5; i++) step(&g);
        g.paused = argc > 3;
        draw_all(&g);
        if (argc > 3 && !strcmp(argv[3], "menu")) {
            struct records r = {{1370, 45, 17420, 12, 100000}, 0};

            for (u32 i = 0; i < GAMES; i++)
                end_game(&r.best[i], SAVE_BLOCKS + i * 0x200);
            limit = waits;
            games();
        }
        picture(argv[2]);
    }
    return 0;
}
