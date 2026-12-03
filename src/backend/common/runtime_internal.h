/* Private declarations shared by the freestanding runtime modules. */
#ifndef TC_BACKEND_COMMON_RUNTIME_INTERNAL_H
#define TC_BACKEND_COMMON_RUNTIME_INTERNAL_H
#include <stddef.h>
#include <stdint.h>
#include "backend/common/rt_abi.h"
#include "backend/common/rt_platform.h"
#include "runtime/alloc.h"
#include "runtime/input.h"
#include "runtime/format.h"
#include "runtime/rt_memory.h"
#include "runtime/semantics.h"
#include "runtime/rt_config.h"
#define TC_RT_RECORD_BUFFER_SIZE 8192u
const TcAllocator *tc_rt_allocator_int(void);
const TcAllocator *tc_rt_allocator_float(void);
_Noreturn void tc_rt_internal_error(const char *message);
extern unsigned long __tc_call_depth;
extern const uint64_t __tc_rt_device_base, __tc_rt_device_size, __tc_rt_device_policy;
extern const uint64_t __tc_rt_heap_base, __tc_rt_heap_size, __tc_rt_checked;
extern const uint64_t __tc_rt_normal_status, __tc_rt_trap_status;
extern const uint8_t __tc_static_region[], __tc_static_region_end[];
extern uint8_t __tc_static_shadow[];
extern const TcRtObjectDesc __tc_static_objects[];
extern const uint64_t __tc_static_object_count;
extern const uint8_t __tc_code_start[], __tc_code_end[];
extern const uint8_t __tc_stack_bottom[], __tc_stack_top[];
TcInput *tc_rt_input_state(void);
_Noreturn void tc_rt_runtime_exit(uint32_t status);
_Noreturn void tc_rt_trap(uint32_t code, uint32_t line, uint32_t column, const char *file);
void tc_rt_frame_enter(const TcRtObjectDesc *objects, size_t count, uintptr_t base,
                       size_t size, uint8_t *shadow, size_t shadow_size);
void tc_rt_frame_leave(void);
void tc_rt_program_init(void);
void *memcpy(void *, const void *, size_t);
void *memmove(void *, const void *, size_t);
void *memset(void *, int, size_t);
#endif
