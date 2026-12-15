/* A stand-in libconcord for exercising Afterglow's failure messages without a remote.
 *
 * Load it through AFTERGLOW_LIBCONCORD. It answers as a Harmony One (arch 12, skin 54,
 * flash 0x1F:0xC8, board 0.5.0) and fails the one step STUB_LIBCONCORD_FAIL names, with
 * libconcord's own error code and message:
 *
 *   not_found   init_concord           LC_ERROR_CONNECT (11)
 *   no_answer   get_identity           LC_ERROR (1)
 *   read        read_config_from_remote LC_ERROR_READ (3)
 *   learn       learn_from_remote      LC_ERROR_INVALID_DATA_FROM_REMOTE (2)
 *   write       update_configuration   LC_ERROR_WRITE (4)
 *   erase       update_configuration   LC_ERROR_ERASE (6)
 *   verify      update_configuration   LC_ERROR_VERIFY (7)
 *   too_large   update_configuration   LC_ERROR_CONFIG_TOO_LARGE (20)
 *
 * Anything else, or unset: every call succeeds. It touches no device. With
 * STUB_LIBCONCORD_FAIL_FILE set instead, the step is the first word of that file, read at
 * each call, so a running window can be moved from one failure to the next.
 * Build: cc -shared -fPIC -o libconcord-stub.so stub_libconcord.c
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef void (*lc_callback)(uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, void *,
                            const uint32_t *);

static int fails(const char *step) {
    const char *chosen = getenv("STUB_LIBCONCORD_FAIL");
    const char *file = getenv("STUB_LIBCONCORD_FAIL_FILE");
    char word[32] = "";
    if (file) {
        FILE *handle = fopen(file, "r");
        if (handle) {
            if (fscanf(handle, "%31s", word) != 1) word[0] = 0;
            fclose(handle);
        }
        chosen = word;
    }
    return chosen && strcmp(chosen, step) == 0;
}

const char *lc_strerror(int err) {
    switch (err) {
    case 0: return "Success";
    case 1: return "Unknown error";
    case 2: return "Invalid data received from remote";
    case 3: return "Error while reading from the remote";
    case 4: return "Error while writing to the remote";
    case 6: return "Error while erasing flash";
    case 7: return "Error while verifying flash";
    case 11: return "Error connecting or finding the remote\nNOTE: if you recently plugged "
                    "in your remote and you have a newer remote, you\nmay need to wait a "
                    "few additional seconds for your remote to be fully\ndetected.";
    case 20: return "The configuration is too large for the remote";
    default: return "Unknown error";
    }
}

int init_concord(void) { return fails("not_found") ? 11 : 0; }
int deinit_concord(void) { return 0; }
const char *get_mfg(void) { return "Logitech"; }
const char *get_model(void) { return "Harmony One"; }
const char *get_codename(void) { return "stub"; }
int get_skin(void) { return 54; }
int get_arch(void) { return 12; }
int get_fw_ver_maj(void) { return 3; }
int get_fw_ver_min(void) { return 0; }
int get_fw_type(void) { return 0; }
int get_hw_ver_maj(void) { return 0; }
int get_hw_ver_min(void) { return 5; }
int get_hw_ver_mic(void) { return 0; }
int get_flash_mfg(void) { return 0x1F; }
int get_flash_id(void) { return 0xC8; }
int get_config_bytes_used(void) { return 100000; }
int get_config_bytes_total(void) { return 3735552; }
int is_config_dump_supported(void) { return 0; }   /* 0 = yes */
int is_config_update_supported(void) { return 0; }
int get_identity(lc_callback cb, void *arg) { (void)cb; (void)arg;
    return fails("no_answer") ? 1 : 0; }
int reset_remote(lc_callback cb, void *arg) { (void)cb; (void)arg; return 0; }
int read_and_parse_file(const char *path, int *kind) { (void)path; *kind = 2; return 0; }
void delete_opfile_obj(void) {}
int update_configuration(lc_callback cb, void *arg, int noreset) {
    (void)cb; (void)arg; (void)noreset;
    if (fails("write")) return 4;
    if (fails("erase")) return 6;
    if (fails("verify")) return 7;
    if (fails("too_large")) return 20;
    return 0;
}
int read_config_from_remote(uint8_t **out, uint32_t *size, lc_callback cb, void *arg) {
    (void)cb; (void)arg;
    if (fails("read")) return 3;
    *out = calloc(16, 1); *size = 16; return 0;
}
void delete_blob(uint8_t *blob) { free(blob); }
int write_config_to_file(uint8_t *in, uint32_t size, const char *path, int binary) {
    (void)in; (void)size; (void)path; (void)binary; return 14;
}
int learn_from_remote(uint32_t *carrier, uint32_t **signal, uint32_t *length,
                      lc_callback cb, void *arg) {
    (void)cb; (void)arg;
    if (fails("learn")) return 2;
    *carrier = 38000; *length = 2; *signal = calloc(2, sizeof(uint32_t));
    (*signal)[0] = 560; (*signal)[1] = 560; return 0;
}
void delete_ir_signal(uint32_t *signal) { free(signal); }
int set_learning_mode(int mode, uint32_t timeout) { (void)mode; (void)timeout; return 0; }
const char *lc_get_trace(void) { return ""; }
void lc_clear_trace(void) {}
void lc_cancel(int on) { (void)on; }
