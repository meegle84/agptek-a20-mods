/*
 * Plays ../games/breaker.c with a simulated player. Linked with the other sources.
 * Usage: harness SEED [PICTURE.ppm]
 */
#include "../games/breaker.c"
#include "games_system.h"

static void check(struct game *g)
{
    s8 moving = g->moving;                          /* drawing everything stops the paddle */

    check_screen(g);
    g->moving = moving;
}

/* A player that follows the ball clears walls; later one that does not look loses. */
static void test_play(void)
{
    struct game g;
    u32 games = 0, walls = 0, most = 0;

    new_game(&g);
    for (int i = 0; i < 400000; i++) {
        u32 score = g.score, level = g.level, bricks = 0;
        int off = g.x / ONE - g.paddle - PADDLE / 2 + (int)(test_random() % 9) - 4;
        int aim = test_random() % 20 && i < 200000 ? off > 6 ? 1 : off < -6 ? -1 : 0 : (int)(test_random() % 3) - 1;

        if (g.held)
            handle_key(&g, KEY_ENTER, PRESSED);
        if (aim != g.moving)
            handle_key(&g, aim < 0 || (!aim && g.moving < 0) ? KEY_PREV : KEY_NEXT, aim ? PRESSED : RELEASED);
        CHECK_THAT(g.moving == aim);
        step(&g);
        CHECK_THAT(g.paddle <= 128 - PADDLE && g.lives <= 3 && g.over == !g.lives);
        CHECK_THAT(g.x >= 0 && g.x <= (128 - BALL) * ONE && g.y >= TOP * ONE && g.y <= (160 - BALL) * ONE);
        CHECK_THAT(g.score >= score && g.score - score <= 4 * ROWS * 2);
        for (int row = 0; row < ROWS; row++)
            bricks += __builtin_popcount(g.bricks[row]);
        CHECK_THAT(bricks > 0);
        walls += g.level != level;
        if (g.level > most)
            most = g.level;
        if (i % 61 == 0 || g.over || g.level != level)
            check(&g);
        if (g.over) {
            games++;
            handle_key(&g, KEY_ENTER, PRESSED);
            CHECK_THAT(!g.over && g.lives == 3 && g.level == 1 && !g.score);
        }
    }
    printf("games %u, walls %u, best level %u\n", games, walls, most);
    CHECK_THAT(games > 2 && walls > 2);
}

/* The side of the paddle that the ball meets decides where it goes. */
static void test_paddle(void)
{
    struct game g;
    int last = -100;

    for (int off = 1 - BALL; off < PADDLE; off++) {
        new_game(&g);
        g.held = 0;
        g.dx = 0;
        g.dy = 24;
        g.x = (g.paddle + off) * ONE;
        g.y = (PADDLE_Y - BALL - 1) * ONE;
        step(&g);
        CHECK_THAT(g.dy == -24 && g.dx >= last && g.dx >= -26 && g.dx <= 26);
        last = g.dx;
    }
    g.x = (g.paddle + PADDLE) * ONE;                /* just past the end */
    g.y = (PADDLE_Y - BALL - 1) * ONE;
    g.dx = 0;
    g.dy = 24;
    for (int i = 0; i < 20 && !g.held; i++)
        step(&g);
    CHECK_THAT(g.held && g.lives == 2);
}

/* The paddle stops when its key goes up, whatever way the system says it, and when the game pauses. */
static void test_keys(void)
{
    struct game g;

    new_game(&g);
    for (u32 up = 0x100; up <= 0x400; up *= 2) {
        handle_key(&g, KEY_NEXT, PRESSED);
        handle_key(&g, KEY_NEXT, HELD);
        CHECK_THAT(g.moving == 1);
        handle_key(&g, KEY_NEXT, up);
        CHECK_THAT(!g.moving);
    }
    handle_key(&g, KEY_PREV, PRESSED);
    handle_key(&g, KEY_RETURN, RELEASED);
    handle_key(&g, KEY_PREV, RELEASED);
    handle_key(&g, KEY_ENTER, PRESSED);
    CHECK_THAT(!g.paused && !g.moving && g.held);   /* the key that goes on does not serve */
    handle_key(&g, KEY_ENTER, PRESSED);
    CHECK_THAT(!g.held);
}

int main(int argc, char **argv)
{
    rng = atoi(argv[1]);
    limit = ~0u;
    test_play();
    test_paddle();
    test_keys();
    quiet = 1;
    limit = waits + 20;
    CHECK_THAT(breaker() == RESULT_MAIN);
    if (argc > 2) {
        struct game g;

        new_game(&g);
        press(&g, KEY_ENTER, PRESSED);
        for (int i = 0; i < 900; i++) {
            int off = g.x / ONE - g.paddle - PADDLE / 2 + (int)(test_random() % 9) - 4;
            g.moving = off > 4 ? 1 : off < -4 ? -1 : 0;
            step(&g);
        }
        draw_all(&g);
        picture(argv[2]);
    }
    return 0;
}
