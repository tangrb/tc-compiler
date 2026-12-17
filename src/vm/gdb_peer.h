#ifndef TC_VM_GDB_PEER_H
#define TC_VM_GDB_PEER_H

#include <sys/types.h>

int tc_gdb_peer_ids_allowed(uid_t peer_uid, gid_t peer_gid,
                            uid_t effective_uid, gid_t effective_gid);
int tc_gdb_peer_allowed(int fd);

#endif
