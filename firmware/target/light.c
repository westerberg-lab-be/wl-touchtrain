/*
 * light -- drive the signal light's gates. See light.h; the patterns are
 * plat_light.c's.
 */
#include "light.h"

#include "hardware/gpio.h"

#include "pins.h"
#include "plat_light.h"

static const uint light_pin[3] = {PIN_LIGHT_R, PIN_LIGHT_G, PIN_LIGHT_A};
static const uint8_t light_bit[3] = {PLAT_LIGHT_R, PLAT_LIGHT_G, PLAT_LIGHT_A};

void light_init(void)
{
    for (unsigned i = 0; i < 3; i++) {
        gpio_init(light_pin[i]);            /* SIO, input, output latch low */
        gpio_put(light_pin[i], false);
        gpio_set_dir(light_pin[i], GPIO_OUT);
    }
}

void light_apply(uint8_t levels)
{
    for (unsigned i = 0; i < 3; i++) {
        gpio_put(light_pin[i], (levels & light_bit[i]) != 0);
    }
}
