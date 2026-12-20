// White-box test of the exact production comparator, independent of host filesystem.
#include "../src/rk_resources.c"
int main(void) {
    const char *pairs[][2] = {
        {"A", "a"}, {"Dir/x", "dir/y"}, {"File", "file/child"},
        {"Case/F", "Case/f"}, {"same", "same"}, {"Dir/x", "Dir/x/y"},
        {"Dir/x", "Dir/y"}, {"a", "ab"}, {"Dir/x", "Other/x"}
    };
    for (size_t i = 0; i < sizeof pairs / sizeof *pairs; i++) {
        int expected = i < 6;
        if (names_collide(pairs[i][0], pairs[i][1]) != expected ||
            names_collide(pairs[i][1], pairs[i][0]) != expected) return 1;
    }
    return 0;
}
