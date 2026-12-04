// RadShift's display, input and game-file layer for doomgeneric: no SDL, no generated script.
// GPL-2.0, like the engine. The page supplies the two "radshift" imports and calls the exports.
#include "doomgeneric.h"
#include "doomkeys.h"
#include <emscripten.h>
#include <stdio.h>

__attribute__((import_module("radshift"), import_name("frame"))) void page_frame(void *pixels);
__attribute__((import_module("radshift"), import_name("now"))) double page_now(void);

#define QUEUE 64
static unsigned short queue[QUEUE];
static unsigned head, tail;

EMSCRIPTEN_KEEPALIVE void press(int key, int down) {
  unsigned next = (head + 1) % QUEUE;
  if (next == tail) return;
  queue[head] = (unsigned short)((down << 8) | (key & 255));
  head = next;
}
int DG_GetKey(int *pressed, unsigned char *key) {
  if (tail == head) return 0;
  *pressed = queue[tail] >> 8;
  *key = queue[tail] & 255;
  tail = (tail + 1) % QUEUE;
  return 1;
}
void DG_Init() {}
void DG_DrawFrame() { page_frame(DG_ScreenBuffer); }
void DG_SleepMs(uint32_t ms) { (void)ms; }
uint32_t DG_GetTicksMs() { return (uint32_t)page_now(); }
void DG_SetWindowTitle(const char *title) { (void)title; }

// The page copies the game file here, then calls start(size). 0 means the copy failed.
EMSCRIPTEN_KEEPALIVE void *room(int size) { return malloc(size); }
EMSCRIPTEN_KEEPALIVE int start(void *wad, int size) {
  static char *args[] = {"engine", "-iwad", "freedoom1.wad", 0};
  FILE *file = fopen("freedoom1.wad", "wb");
  if (!file) return 0;
  size_t wrote = fwrite(wad, 1, size, file);
  fclose(file);
  free(wad);
  if (wrote != (size_t)size) return 0;
  doomgeneric_Create(3, args);
  return 1;
}
EMSCRIPTEN_KEEPALIVE void tick(void) { doomgeneric_Tick(); }
