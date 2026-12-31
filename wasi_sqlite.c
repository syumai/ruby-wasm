/* SQLite's WASI unix-dotfile VFS serializes even readers. Private files in
 * one single-threaded reactor can instead coordinate using their inodes.
 * All storage and journal I/O stays in SQLite's upstream Unix VFS. */
#include <sqlite3.h>
#include <string.h>
#include <sys/stat.h>

typedef struct GuestFile GuestFile;
typedef struct Database Database;
struct Database {
    dev_t dev;
    ino_t ino;
    GuestFile *files;
    void **regions;
    int count, size;
    Database *next;
};

struct GuestFile {
    sqlite3_io_methods io; /* first, so pMethods identifies this handle */
    const sqlite3_io_methods *original;
    Database *db;
    GuestFile *next;
    int level, mapped;
    unsigned shared, exclusive;
};

static Database *databases;
static sqlite3_vfs guest_vfs;
static sqlite3_vfs *fallback, *storage;

static GuestFile *handle(sqlite3_file *file) {
    return (GuestFile *)file->pMethods;
}

static int lock_file(sqlite3_file *file, int level) {
    GuestFile *f = handle(file);
    if (level <= f->level) return SQLITE_OK;
    for (GuestFile *other = f->db->files; other; other = other->next) {
        if (other == f) continue;
        if (level == SQLITE_LOCK_SHARED && other->level >= SQLITE_LOCK_PENDING)
            return SQLITE_BUSY;
        if (level >= SQLITE_LOCK_RESERVED && other->level >= SQLITE_LOCK_RESERVED)
            return SQLITE_BUSY;
    }
    if (level == SQLITE_LOCK_EXCLUSIVE) {
        f->level = SQLITE_LOCK_PENDING;
        for (GuestFile *other = f->db->files; other; other = other->next)
            if (other != f && other->level != SQLITE_LOCK_NONE) return SQLITE_BUSY;
    }
    f->level = level;
    return SQLITE_OK;
}

static int unlock_file(sqlite3_file *file, int level) {
    GuestFile *f = handle(file);
    if (level < f->level) f->level = level;
    return SQLITE_OK;
}

static int reserved(sqlite3_file *file, int *result) {
    *result = 0;
    for (GuestFile *f = handle(file)->db->files; f; f = f->next)
        if (f->level >= SQLITE_LOCK_RESERVED) *result = 1;
    return SQLITE_OK;
}

static int control(sqlite3_file *file, int op, void *arg) {
    GuestFile *f = handle(file);
    if (op == SQLITE_FCNTL_LOCKSTATE) {
        *(int *)arg = f->level;
        return SQLITE_OK;
    }
    return f->original->xFileControl(file, op, arg);
}

static void clear_index(Database *db) {
    for (int i = 0; i < db->count; ++i) sqlite3_free(db->regions[i]);
    sqlite3_free(db->regions);
    db->regions = NULL;
    db->size = db->count = 0;
}

/* SQLite needs stable region pointers even as the WAL index grows. */
static int map_index(sqlite3_file *file, int page, int size, int extend,
                     void volatile **out) {
    GuestFile *f = handle(file);
    Database *db = f->db;
    *out = NULL;
    if (page < 0 || size <= 0 || (db->size && db->size != size))
        return SQLITE_IOERR_SHMMAP;
    f->mapped = 1;
    if (page >= db->count) {
        if (!extend) return SQLITE_OK;
        if ((sqlite3_uint64)page + 1 > (32u << 20) / (unsigned)size)
            return SQLITE_IOERR_SHMSIZE;
        void **regions = sqlite3_realloc64(db->regions, (page + 1) * sizeof(void *));
        if (!regions) return SQLITE_NOMEM;
        db->regions = regions;
        db->size = size;
        while (db->count <= page) {
            void *region = sqlite3_malloc(size);
            if (!region) return SQLITE_NOMEM;
            memset(region, 0, size);
            regions[db->count++] = region;
        }
    }
    *out = db->regions[page];
    return SQLITE_OK;
}

static int lock_index(sqlite3_file *file, int offset, int n, int flags) {
    GuestFile *f = handle(file);
    if (offset < 0 || n < 1 || n > SQLITE_SHM_NLOCK || offset > SQLITE_SHM_NLOCK - n)
        return SQLITE_IOERR_SHMLOCK;
    unsigned mask = ((1u << n) - 1) << offset;
    if (flags & SQLITE_SHM_UNLOCK) {
        f->shared &= ~mask;
        f->exclusive &= ~mask;
        return SQLITE_OK;
    }
    int exclusive = flags & SQLITE_SHM_EXCLUSIVE;
    for (GuestFile *other = f->db->files; other; other = other->next) {
        if (other == f) continue;
        if (mask & (other->exclusive | (exclusive ? other->shared : 0)))
            return SQLITE_BUSY;
    }
    if (exclusive) f->exclusive |= mask;
    else f->shared |= mask;
    return SQLITE_OK;
}

static void barrier(sqlite3_file *file) {
    (void)file; /* one WASI thread, no memory shared between reactors */
}

static int unmap_index(sqlite3_file *file, int remove) {
    GuestFile *f = handle(file);
    f->shared = f->exclusive = 0;
    f->mapped = 0;
    if (remove) {
        for (GuestFile *other = f->db->files; other; other = other->next)
            if (other->mapped) return SQLITE_OK;
        clear_index(f->db);
    }
    return SQLITE_OK;
}

static int close_file(sqlite3_file *file) {
    GuestFile *f = handle(file);
    Database *db = f->db;
    GuestFile **link = &db->files;
    while (*link != f) link = &(*link)->next;
    *link = f->next;
    if (!db->files) {
        Database **entry = &databases;
        while (*entry != db) entry = &(*entry)->next;
        *entry = db->next;
        clear_index(db);
        sqlite3_free(db);
    }
    file->pMethods = f->original;
    sqlite3_free(f);
    return file->pMethods->xClose(file);
}

static int guest_open(sqlite3_vfs *vfs, const char *name, sqlite3_file *file,
                      int flags, int *actual) {
    (void)vfs;
    /* Keep dot-file locks on the host-backed mount. Temporary files,
     * journals and WAL files don't participate in main database locks. */
    if (!(flags & SQLITE_OPEN_MAIN_DB) || !name || name[0] != '/' ||
        !strncmp(name, "/data/", 6) || !strcmp(name, "/data"))
        return fallback->xOpen(fallback, name, file, flags, actual);
    int rc = storage->xOpen(storage, name, file, flags, actual);
    if (rc != SQLITE_OK) return rc;
    struct stat st;
    if (stat(name, &st) != 0) {
        rc = SQLITE_IOERR_FSTAT;
        goto fail;
    }
    GuestFile *f = sqlite3_malloc(sizeof(*f));
    rc = SQLITE_NOMEM;
    if (!f) goto fail;
    memset(f, 0, sizeof(*f));
    Database *db = databases;
    while (db && (db->dev != st.st_dev || db->ino != st.st_ino)) db = db->next;
    if (!db) {
        db = sqlite3_malloc(sizeof(*db));
        if (!db) { sqlite3_free(f); goto fail; }
        *db = (Database){.dev = st.st_dev, .ino = st.st_ino, .next = databases};
        databases = db;
    }
    f->db = db;
    f->next = db->files;
    db->files = f;
    f->original = file->pMethods;
    f->io = *f->original;
    f->io.iVersion = 2;
    f->io.xClose = close_file;
    f->io.xLock = lock_file;
    f->io.xUnlock = unlock_file;
    f->io.xCheckReservedLock = reserved;
    f->io.xFileControl = control;
    f->io.xShmMap = map_index;
    f->io.xShmLock = lock_index;
    f->io.xShmBarrier = barrier;
    f->io.xShmUnmap = unmap_index;
    file->pMethods = &f->io;
    return SQLITE_OK;
fail:
    file->pMethods->xClose(file);
    file->pMethods = NULL;
    return rc;
}

int gruby_sqlite_init(const char *unused) {
    (void)unused;
    fallback = sqlite3_vfs_find("unix-dotfile");
    storage = sqlite3_vfs_find("unix-none");
    if (!fallback || !storage) return SQLITE_ERROR;
    guest_vfs = *fallback;
    guest_vfs.zName = "wasi-guest";
    guest_vfs.xOpen = guest_open;
    /* wasm2go's MemFS has a private root on device 1, inode 1. Other
     * hosts retain their platform default, including Node WASI preopens. */
    struct stat root;
    int private_root = stat("/", &root) == 0 && root.st_dev == 1 && root.st_ino == 1;
    return sqlite3_vfs_register(&guest_vfs, private_root);
}
