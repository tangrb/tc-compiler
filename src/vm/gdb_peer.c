#if defined(__APPLE__)
#define _DARWIN_C_SOURCE
#else
#define _POSIX_C_SOURCE 200809L
#if defined(__linux__)
#define _GNU_SOURCE
#endif
#endif

#include "vm/gdb_peer.h"

#include <sys/socket.h>
#include <unistd.h>

int tc_gdb_peer_ids_allowed(uid_t peer_uid, gid_t peer_gid,
                            uid_t effective_uid, gid_t effective_gid) {
    if (peer_uid == (uid_t)-1 || peer_gid == (gid_t)-1) {
        return 0;
    }
    return peer_uid == effective_uid && peer_gid == effective_gid;
}

int tc_gdb_peer_allowed(int fd) {
#if defined(__APPLE__)
    uid_t uid;
    gid_t gid;
    if (getpeereid(fd, &uid, &gid) != 0) {
        return 0;
    }
    return tc_gdb_peer_ids_allowed(uid, gid, geteuid(), getegid());
#elif defined(__linux__)
    struct ucred credential;
    socklen_t length = sizeof(credential);
    if (getsockopt(fd, SOL_SOCKET, SO_PEERCRED, &credential, &length) != 0 ||
        length != sizeof(credential)) {
        return 0;
    }
    return tc_gdb_peer_ids_allowed(credential.uid, credential.gid,
                                   geteuid(), getegid());
#else
    (void)fd;
    return 0;
#endif
}
