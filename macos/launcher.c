/* Murmur.app's executable. Spawns the project's Python (app.py) as a child and waits.
 *
 * Spawning (not exec) is the point: macOS attributes a child's Microphone, Accessibility and
 * Input Monitoring use to the app that launched it, so permissions are granted to Murmur.app,
 * not to Terminal or to the Python binary. MURMUR_HOME is baked in at build time (make_app.sh).
 */
#include <signal.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/wait.h>
#include <unistd.h>
#include <fcntl.h>

extern char **environ;
static pid_t child = -1;

static void forward(int sig) {
    if (child > 0) kill(child, sig);
}

int main(void) {
    const char *home = MURMUR_HOME;
    char python[4096], script[4096], logpath[4096];
    snprintf(python, sizeof python, "%s/.venv/bin/python", home);
    snprintf(script, sizeof script, "%s/app.py", home);
    snprintf(logpath, sizeof logpath, "%s/Library/Logs/Murmur.log", getenv("HOME") ? getenv("HOME") : "/tmp");
    if (chdir(home) != 0) { perror("Murmur: project folder missing"); return 1; }

    posix_spawn_file_actions_t fa;
    posix_spawn_file_actions_init(&fa);
    posix_spawn_file_actions_addopen(&fa, 1, logpath, O_WRONLY | O_CREAT | O_APPEND, 0600);
    posix_spawn_file_actions_adddup2(&fa, 1, 2);

    char *argv[] = {python, "-u", script, NULL};
    if (posix_spawn(&child, python, &fa, NULL, argv, environ) != 0) { perror("Murmur: spawn"); return 1; }
    signal(SIGTERM, forward);
    signal(SIGINT, forward);
    signal(SIGHUP, forward);

    int status = 0;
    while (waitpid(child, &status, 0) < 0) {}
    return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
}
