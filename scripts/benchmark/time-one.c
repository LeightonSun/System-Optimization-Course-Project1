// Time a single process tree root. Python pins the CPU and opens stdin.
// With --expect-stdout, stdout is a normal seekable memory file. Programs
// such as GNU grep may stop on the first match if stdout is /dev/null.
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

static uint64_t nanos(struct timespec T) {
  return (uint64_t)T.tv_sec * 1000000000 + T.tv_nsec;
}

static uint64_t cpuNanos(struct timeval T) {
  return (uint64_t)T.tv_sec * 1000000000 + (uint64_t)T.tv_usec * 1000;
}

static int readBlock(int File, char *Buffer, size_t Length) {
  while (Length) {
    ssize_t Got = read(File, Buffer, Length);
    if (Got < 0 && errno == EINTR)
      continue;
    if (Got <= 0)
      return 0;
    Buffer += Got;
    Length -= (size_t)Got;
  }
  return 1;
}

static int sameOutput(int Actual, const char *Reference) {
  int Ref = open(Reference, O_RDONLY | O_CLOEXEC);
  struct stat A, B;
  if (Ref < 0 || fstat(Actual, &A) || fstat(Ref, &B) ||
      A.st_size != B.st_size || lseek(Actual, 0, SEEK_SET) < 0)
    return 0;

  char Left[65536], Right[65536];
  for (off_t Remaining = A.st_size; Remaining > 0;) {
    size_t Size = Remaining < (off_t)sizeof(Left) ? (size_t)Remaining
                                                : sizeof(Left);
    if (!readBlock(Actual, Left, Size) || !readBlock(Ref, Right, Size) ||
        memcmp(Left, Right, Size))
      return 0;
    Remaining -= (off_t)Size;
  }
  return close(Ref) == 0;
}

int main(int argc, char **argv) {
  const char *Reference = NULL;
  int Arg = 1;
  if (argc >= 4 && !strcmp(argv[1], "--expect-stdout")) {
    Reference = argv[2];
    Arg = 3;
  }
  if (argc <= Arg || argv[Arg][0] != '/') {
    fprintf(stderr, "Expected [--expect-stdout FILE] /absolute/program ...\n");
    return 2;
  }
  int Sink = open("/dev/null", O_WRONLY | O_CLOEXEC);
  int Output = Reference ? memfd_create("bolt-output", MFD_CLOEXEC) : Sink;
  struct timespec Start, End;
  if (Sink < 0 || Output < 0 || clock_gettime(CLOCK_MONOTONIC, &Start) != 0) {
    perror("prepare timing");
    return 1;
  }
  pid_t Child = fork();
  if (Child == -1) {
    perror("fork");
    return 1;
  }
  if (!Child) {
    if (dup2(Output, STDOUT_FILENO) == -1 || dup2(Sink, STDERR_FILENO) == -1)
      _exit(126);
    alarm(420);
    execv(argv[Arg], &argv[Arg]);
    _exit(127);
  }
  int Status;
  struct rusage Usage;
  pid_t Done;
  do {
    Done = wait4(Child, &Status, 0, &Usage);
  } while (Done == -1 && errno == EINTR);
  if (Done != Child || clock_gettime(CLOCK_MONOTONIC, &End) != 0) {
    perror("finish timing");
    return 1;
  }
  if (!WIFEXITED(Status) || WEXITSTATUS(Status) != 0) {
    fprintf(stderr, "Timed command failed (wait status %d)\n", Status);
    return 1;
  }
  // Verification never contributes to the measured interval.
  if (Reference && !sameOutput(Output, Reference)) {
    fprintf(stderr, "Timed stdout differs from %s\n", Reference);
    return 1;
  }
  printf("%" PRIu64 " %" PRIu64 " %ld %ld\n", nanos(End) - nanos(Start),
         cpuNanos(Usage.ru_utime) + cpuNanos(Usage.ru_stime), Usage.ru_maxrss,
         Usage.ru_nivcsw);
  return 0;
}
