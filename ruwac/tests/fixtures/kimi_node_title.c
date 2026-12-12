/* Generated terminal receiver with the foreground title used by Kimi Code's Node runtime. */
#define _DEFAULT_SOURCE
#include <fcntl.h>
#include <stdlib.h>
#include <sys/prctl.h>
#include <termios.h>
#include <unistd.h>

int main(void)
{
    const char *path = getenv("RUWAC_KIMI_FIXTURE_LOG");
    struct termios mode;
    if (!path || prctl(PR_SET_NAME, "kimi-code", 0, 0, 0) < 0 || tcgetattr(0, &mode) < 0)
        return 1;
    int log = open(path, O_WRONLY | O_CREAT | O_EXCL, 0600);
    if (log < 0)
        return 1;
    cfmakeraw(&mode);
    if (tcsetattr(0, TCSANOW, &mode) < 0)
        return 1;
    const char ready[] = "\033[?1049h\033[?1000h\033[?1002h\033[?1003h\033[?1006h"
                         "\033[2J\033[3;1HGenerated Kimi selection\033[5;1HKIMI_NODE_READY";
    if (write(1, ready, sizeof(ready) - 1) != sizeof(ready) - 1)
        return 1;
    char input[256];
    ssize_t count;
    while ((count = read(0, input, sizeof(input))) > 0) {
        if (write(log, input, count) != count)
            return 1;
    }
    return count < 0;
}
