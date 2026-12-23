#include "tap.h"

#include <string.h>

/* A decimal u32 at *p, which moves past it. */
static bool number(const char **p, uint32_t *out) {
    uint64_t v = 0;
    const char *s = *p;
    if (*s < '0' || *s > '9') return false;
    for (; *s >= '0' && *s <= '9'; s++) {
        v = v * 10 + (uint64_t)(*s - '0');
        if (v > UINT32_MAX) return false;
    }
    *p = s;
    *out = (uint32_t)v;
    return true;
}

bool tap_parse(const char *line, tap_cmd_t *cmd) {
    memset(cmd, 0, sizeof *cmd);
    cmd->op = *line;
    if (*line == '\0') return false;
    const char *p = line + 1;
    switch (cmd->op) {
    case 'V':
    case 'W':
        break;
    case 'P':
        if (!number(&p, &cmd->n)) return false;
        break;
    case 'T':
        if (!number(&p, &cmd->n) || *p++ != ' ' || !number(&p, &cmd->threshold) || *p++ != ' ' ||
            !number(&p, &cmd->blank_us))
            return false;
        if (cmd->threshold < 1 || cmd->threshold > 2048 || cmd->blank_us >= TAP_COIL_US) return false;
        break;
    default:
        return false;
    }
    return *p == '\0';
}

void tap_begin(tap_t *t, uint64_t fire_us, uint16_t baseline, uint16_t threshold, uint32_t blank_us) {
    memset(t, 0, sizeof *t);
    t->fire_us = t->last_us = fire_us;
    t->impact_us = -1;
    t->baseline = baseline;
    t->threshold = threshold;
    t->blank_us = blank_us;
}

bool tap_sample(tap_t *t, uint64_t now_us, uint16_t adc) {
    uint64_t dt = now_us - t->fire_us;
    uint64_t gap = now_us - t->last_us;
    t->last_us = now_us;
    if (gap > t->max_gap_us) t->max_gap_us = (uint32_t)gap;
    if (dt >= TAP_LISTEN_US) return false;

    uint16_t swing = adc > t->baseline ? (uint16_t)(adc - t->baseline) : (uint16_t)(t->baseline - adc);
    uint16_t *slot = &t->env[dt * TAP_ENV / TAP_LISTEN_US];
    if (swing > *slot) *slot = swing;
    if (dt >= t->blank_us && dt < TAP_COIL_US) {
        if (swing > t->peak) t->peak = swing;
        if (t->impact_us < 0 && swing >= t->threshold) t->impact_us = (int64_t)now_us;
    }
    return true;
}

bool tap_coil_on(const tap_t *t, uint64_t now_us) { return now_us - t->fire_us < TAP_COIL_US; }

size_t tap_size(void) { return sizeof(tap_t); }
