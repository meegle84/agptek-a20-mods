/*
 * The main loop of a game: pause, screen saver, saved game and exit. A game defines before it
 *     struct game         with last_step, over, paused and, as its last word, check
 *     new_game, draw_all  draw_all also shows the message of a paused or finished game
 *     press               a key, while playing
 *     step_time, step     milliseconds between steps, and what happens then
 *     KEY_ACTIONS         optional: when press is called
 */
#ifndef KEY_ACTIONS
#define KEY_ACTIONS     (PRESSED | HELD)
#endif

/* Return 1 if the key ends the game. */
NOINLINE u32 handle_key(struct game *g, u32 key, u32 action)
{
    if (key == KEY_RETURN) {
        /* The first press pauses, the second one leaves. */
        if (action != RELEASED)
            return 0;
        if (g->over || g->paused)
            return 1;
        g->paused = 1;
        draw_all(g);
    } else if (g->paused) {
        if (action & PRESSED) {
            g->paused = 0;
            draw_all(g);
            g->last_step = CLOCK();
        }
    } else if (g->over) {
        if (key == KEY_ENTER && action & PRESSED)
            new_game(g);
    } else if (action & KEY_ACTIONS) {
        press(g, key, action);
    }
    return 0;
}

NOINLINE u32 run(struct game *g, u32 save_address)
{
    struct key_msg key;
    u32 result;

    if (load_game(g, sizeof(*g), save_address)) {
        g->paused = 1;
        draw_all(g);
    } else {
        new_game(g);
    }
    for (;;) {
        result = poll(&key, &g->paused);
        if (g->over)
            g->paused = 0;
        if (result == RESULT_NULL && key.key && handle_key(g, key.key, key.action))
            result = RESULT_MAIN;
        if (result == RESULT_REDRAW) {
            draw_all(g);
            g->last_step = CLOCK();
        } else if (result != RESULT_NULL) {
            break;
        }
        if (!g->over && !g->paused && CLOCK() - g->last_step >= step_time(g))
            step(g);
        WAIT_10MS();
    }
    save_game(g, sizeof(*g), save_address, g->over);
    return result;
}
