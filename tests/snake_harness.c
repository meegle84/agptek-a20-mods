/*
 * Plays ../games/snake.c with a simulated player. Linked with the other sources.
 * Usage: harness SEED [PICTURE.ppm]
 */
#include "../games/snake.c"
#include "games_system.h"

/* The snake is one path from the tail to the head, and there is one piece of food. */
static void check_board(struct game *g)
{
    u32 cells = 0, food = 0, length = 1, x = g->tail_x, y = g->tail_y;

    for (u32 i = 0; i < WIDTH * HEIGHT; i++) {
        u32 value = get_cell(g, i % WIDTH, i / WIDTH);

        CHECK_THAT(value <= FOOD);
        food += value == FOOD;
        cells += value != FOOD && value != EMPTY;
    }
    while (x != g->head_x || y != g->head_y) {
        u32 way = get_cell(g, x, y) - 1;

        CHECK_THAT(way < 4 && length <= cells);
        x += step_x[way];
        y += step_y[way];
        length++;
    }
    CHECK_THAT(length == cells && cells == START + g->score);
    CHECK_THAT(food == 1 || (g->over && cells == WIDTH * HEIGHT));
}

static const u8 codes[] = {KEY_UP, KEY_NEXT, KEY_DOWN, KEY_PREV};

/* The key of a free cell next to the head, the nearest to the food. */
static u32 good_key(struct game *g)
{
    int food = 0, best = 1000, way = 0;

    while (get_cell(g, food % WIDTH, food / WIDTH) != FOOD)
        food++;
    for (int i = 0; i < 4; i++) {
        int x = g->head_x + step_x[i], y = g->head_y + step_y[i];
        int far = abs(x - food % WIDTH) + abs(y - food / WIDTH);
        u32 cell = (u32)x < WIDTH && (u32)y < HEIGHT ? get_cell(g, x, y) : 1;

        if ((cell == EMPTY || cell == FOOD) && far < best) {
            best = far;
            way = i;
        }
    }
    return codes[way];
}

/* Good and random turns: the board and the screen stay right. */
static void test_play(void)
{
    struct game g;
    u32 games = 0, best = 0;

    new_game(&g);
    for (int i = 0; i < 60000; i++) {
        if (test_random() % 40)
            handle_key(&g, good_key(&g), PRESSED);
        else
            for (int n = test_random() % 4; n; n--)
                handle_key(&g, codes[test_random() % 4], test_random() % 4 ? PRESSED : HELD);
        CHECK_THAT(g.turns <= 2);
        step(&g);
        check_board(&g);
        if (i % 16 == 0 || g.over)
            check_screen(&g);
        if (g.score > best)
            best = g.score;
        if (g.over) {
            games++;
            handle_key(&g, KEY_NEXT, PRESSED);
            CHECK_THAT(g.over);
            handle_key(&g, KEY_ENTER, PRESSED);
            CHECK_THAT(!g.over && !g.score);
        }
    }
    CHECK_THAT(games > 10 && best > 20);
    printf("games %u, best %u\n", games, best);
}

static void test_turns(void)
{
    struct game g;

    new_game(&g);                                   /* it goes right */
    press(&g, KEY_PREV, PRESSED);
    press(&g, KEY_NEXT, PRESSED);
    press(&g, KEY_UP, HELD);
    press(&g, KEY_ENTER, PRESSED);
    CHECK_THAT(!g.turns);
    press(&g, KEY_UP, PRESSED);
    press(&g, KEY_DOWN, PRESSED);                   /* the opposite of the turn that waits */
    press(&g, KEY_PREV, PRESSED);
    press(&g, KEY_DOWN, PRESSED);                   /* no room for a third one */
    CHECK_THAT(g.turns == 2);
    step(&g);
    CHECK_THAT(g.way == 0 && g.head_x == 6 && g.head_y == HEIGHT / 2 - 1);
    step(&g);
    CHECK_THAT(g.way == 3 && g.head_x == 5 && !g.turns && !g.over);
}

/* A circle of 288 cells through the whole board: the snake eats until it fills it. */
static void test_full_board(void)
{
    struct game g;
    u32 steps = 0, last = step_time(&(struct game){0});

    new_game(&g);
    while (!g.over) {
        u32 x = g.head_x, y = g.head_y, way;

        /* Right along even rows and left along odd ones, from column 1; back up by column 0. */
        if (x == 0)
            way = y ? 0 : 1;
        else if (y % 2 == 0)
            way = x < WIDTH - 1 ? 1 : 2;
        else
            way = x > 1 || y == HEIGHT - 1 ? 3 : 2;
        if (way == (g.way ^ 2u))                    /* only at the start */
            way = 2;
        press(&g, codes[way], PRESSED);
        step(&g);
        CHECK_THAT(step_time(&g) <= last && step_time(&g) >= 80);
        last = step_time(&g);
        check_board(&g);
        CHECK_THAT(++steps < 100000);
    }
    CHECK_THAT(g.score == WIDTH * HEIGHT - START);
    check_screen(&g);
}

/* Following its own tail is not a crash; the edge is. */
static void test_crashes(void)
{
    struct game g;

    new_game(&g);
    for (int i = 0; i < WIDTH; i++)
        step(&g);
    CHECK_THAT(g.over && g.head_x == WIDTH - 1);
    memset(&g, 0, sizeof(g));
    set_cell(&g, 5, 5, 2);                          /* a square of 4 cells: right, down, left */
    set_cell(&g, 6, 5, 3);
    set_cell(&g, 6, 6, 4);
    set_cell(&g, 5, 6, 1);
    set_cell(&g, 0, 0, FOOD);
    g.score = 1;
    g.tail_x = g.tail_y = g.head_x = 5;
    g.head_y = 6;
    g.way = 0;
    for (int i = 0; i < 9; i++) {
        static const u8 codes[] = {KEY_NEXT, KEY_DOWN, KEY_PREV, KEY_UP};

        step(&g);
        CHECK_THAT(!g.over);
        check_board(&g);
        press(&g, codes[i % 4], PRESSED);
    }
}

static void test_save(void)
{
    struct game g;

    memset(saved, 0, sizeof(saved));
    quiet = 1;
    limit = waits + 60;                             /* 600 ms: two steps */
    CHECK_THAT(snake() == RESULT_MAIN);
    CHECK_THAT(load_game(&g, sizeof(g), SAVE_SNAKE) && g.paused && g.head_x == 8);
    limit = waits;                                  /* opens paused, so one press leaves it */
    CHECK_THAT(snake() == RESULT_MAIN && screen[73][0] == WHITE);
    CHECK_THAT(load_game(&g, sizeof(g), SAVE_SNAKE) && g.head_x == 8);
    limit = waits + 600;                            /* it goes on and dies at the edge */
    key_queue[keys++] = PRESSED | KEY_ENTER;
    CHECK_THAT(snake() == RESULT_MAIN && !load_game(&g, sizeof(g), SAVE_SNAKE));
    quiet = 0;
}

int main(int argc, char **argv)
{
    rng = atoi(argv[1]);
    limit = ~0u;
    test_play();
    test_turns();
    test_full_board();
    test_crashes();
    test_save();
    if (argc > 2) {
        struct game g;

        do {
            new_game(&g);
            for (int i = 0; i < 400 && !g.over && g.score < 12; i++) {
                press(&g, good_key(&g), PRESSED);
                step(&g);
            }
        } while (g.score < 12);
        draw_all(&g);
        picture(argv[2]);
    }
    return 0;
}
