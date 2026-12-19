// Emit only debounced transitions. A key already held at boot must be released first.
#include <gpiod.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <sys/prctl.h>
#include <signal.h>

int main(int argc, char **argv) {
    if (prctl(PR_SET_PDEATHSIG, SIGTERM) || getppid() == 1) return 1;
    if (argc != 2) return 2;
    unsigned pin = (unsigned)strtoul(argv[1], NULL, 10);
    if (pin > 31) return 2;
    struct gpiod_chip *chip = gpiod_chip_open("/dev/gpiochip0");
    struct gpiod_line_config *config = gpiod_line_config_new();
    struct gpiod_line_settings *input = gpiod_line_settings_new();
    struct gpiod_request_config *client = gpiod_request_config_new();
    if (!chip || !config || !input || !client) return 3;
    gpiod_request_config_set_consumer(client, "doorbell");
    if (gpiod_line_settings_set_direction(input, GPIOD_LINE_DIRECTION_INPUT) ||
        gpiod_line_config_add_line_settings(config, &pin, 1, input)) return 4;
    struct gpiod_line_request *req = gpiod_chip_request_lines(chip, client, config);
    if (!req) { perror("request"); return 5; }
    int stable = -1, prev = -1, ticks = 0;
    for (;;) {
        int bit = gpiod_line_request_get_value(req, pin);
        if (bit < 0) return 6;
        ticks = (bit == prev) ? ticks+1 : 1;
        if (ticks == 4 && stable != bit) {
            if (stable < 0) puts(bit ? "ready" : "held");
            else if (!bit) puts("press");
            else puts("release");
            fflush(stdout);
            stable = bit;
        }
        if (ticks > 4) ticks = 5;
        prev = bit;
        usleep(10000);
    }
}
