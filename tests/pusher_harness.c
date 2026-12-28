/*
 * Plays ../games/pusher.c with a simulated player. Linked with the other sources. test_games.py solves
 * the levels; here random play checks the rules, the undo and the drawing.
 * Usage: harness SEED [PICTURE.ppm]
 */
#include "../games/pusher.c"
#include "games_system.h"

static const u8 codes[] = {KEY_UP, KEY_NEXT, KEY_DOWN, KEY_PREV};

static int wall(struct game *g, int x, int y)
{
    return x < 0 || y < 0 || x > 7 || y > 7 || levels[g->level].walls[y] >> x & 1;
}

static int box_at(struct game *g, int x, int y)
{
    for (int i = 0; i < 4; i++)
        if (g->box[i] == y * 8 + x)
            return i;
    return -1;
}

static void test_play(void)
{
    static const int dx[4] = {0, 1, 0, -1}, dy[4] = {-1, 0, 1, 0};
    struct game g, history[MOVES + 1];
    u32 solved = 0, pushed = 0;

    for (u32 level = 0; level < LEVELS; level++) {
        u32 count = 0;

        start_level(&g, level);
        for (int i = 0; i < 1500 && !g.solved; i++) {
            u32 way = test_random() % 4;
            int x = g.player % 8 + dx[way], y = g.player / 8 + dy[way], box = box_at(&g, x, y);
            int moves = !wall(&g, x, y)
                && (box < 0 || (!wall(&g, x + dx[way], y + dy[way]) && box_at(&g, x + dx[way], y + dy[way]) < 0));
            struct game before = g;

            if (count == MOVES + 1)
                memmove(history, history + 1, MOVES * sizeof(g)), count--;
            history[count++] = g;
            handle_key(&g, codes[way], test_random() % 4 ? PRESSED : HELD);
            if (!moves) {
                CHECK_THAT(!memcmp(&g, &before, sizeof(g)));
                count--;
            } else {
                CHECK_THAT(g.player == y * 8 + x);
                for (int k = 0; k < 4; k++)
                    CHECK_THAT(g.box[k] == (k == box ? (y + dy[way]) * 8 + x + dx[way] : before.box[k]));
                pushed += box >= 0;
            }
            if (i % 8 == 0)
                check_screen(&g);
            if (i % 200 == 199 && !g.solved) {      /* take back all that is kept */
                u32 kept = g.moves;

                CHECK_THAT(kept == (count < MOVES ? count : MOVES));
                while (kept--) {
                    count--;
                    handle_key(&g, KEY_ENTER, PRESSED);
                    CHECK_THAT(g.player == history[count].player && !memcmp(g.box, history[count].box, 4));
                }
                CHECK_THAT(!g.moves);
                handle_key(&g, KEY_ENTER, PRESSED);
                check_screen(&g);
                count = 0;
            }
            if (i % 200 == 100 && !g.solved) {      /* start again */
                handle_key(&g, KEY_ENTER, HELD);
                CHECK_THAT(g.level == level && !g.moves && g.player == levels[level].player);
                CHECK_THAT(!memcmp(g.box, levels[level].box, 4));
                count = 0;
            }
        }
        solved += g.solved;
    }
    CHECK_THAT(pushed > 200);
    printf("solved by chance %u, pushes %u\n", solved, pushed);
}

/* The last push solves the level, and the next one comes after a while. The level is kept. */
static void test_next(void)
{
    struct records r;
    struct game g;

    memset(saved, 0, sizeof(saved));                /* random play may have left a record */
    for (u32 level = 0; level < LEVELS; level += LEVELS - 1) {
        u32 goal = levels[level].goal[0], way;

        start_level(&g, level);
        for (int i = 0; i < 4; i++)
            g.box[i] = levels[level].goal[i];
        for (way = 0; way < 4; way++) {             /* put one box a cell before its goal */
            u32 from = next_cell(&g, goal, way ^ 2), behind = from == 255 ? 255 : next_cell(&g, from, way ^ 2);

            if (behind == 255 || find(g.box, from) < 4 || find(g.box, behind) < 4)
                continue;
            g.box[0] = from;
            g.player = behind;
            break;
        }
        CHECK_THAT(way < 4 && step_time(&g) == ~0u);
        draw_all(&g);
        press(&g, codes[way], PRESSED);
        CHECK_THAT(g.solved && step_time(&g) == SOLVED_TIME && screen[73][0] == WHITE);
        CHECK_THAT(load_game(&r, sizeof(r), SAVE_RECORDS) && r.best[3] == level + 1);
        check_screen(&g);
        press(&g, codes[way ^ 2], PRESSED);
        CHECK_THAT(g.player != 255 && g.solved);
        step(&g);
        CHECK_THAT(!g.solved && g.level == (level + 1) % LEVELS);
    }
    start_level(&g, 7);
    save_game(&g, sizeof(g), SAVE_PUSHER, 0);
    quiet = 1;
    limit = waits + 20;
    key_queue[keys++] = PRESSED | KEY_ENTER;
    CHECK_THAT(pusher() == RESULT_MAIN && load_game(&g, sizeof(g), SAVE_PUSHER) && g.level == 7);
}

int main(int argc, char **argv)
{
    rng = atoi(argv[1]);
    limit = ~0u;
    test_play();
    test_next();
    if (argc > 2) {
        struct game g;

        start_level(&g, 12);
        picture(argv[2]);
    }
    return 0;
}
