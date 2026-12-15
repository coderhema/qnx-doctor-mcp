/*
 * QNX Doctor build/run probe for QNX 8.0.
 *
 * Compiled on the host with qcc (QNX SDP 8.0), copied to the guest, and run
 * over SSH. This program only reads the kernel version and prints a marker.
 * It makes no system changes.
 */
#include <stdio.h>
#include <sys/neutrino.h>
#include <sys/syspage.h>

int main(void)
{
    /* uname is a POSIX call available on QNX; keep output simple. */
    {
        FILE *pipe = popen("uname -r", "r");
        char release[64] = {0};
        if (pipe != NULL) {
            if (fgets(release, sizeof(release), pipe) != NULL) {
                /* strip trailing newline */
                for (int i = 0; release[i] != '\0'; ++i) {
                    if (release[i] == '\n') {
                        release[i] = '\0';
                        break;
                    }
                }
            }
            pclose(pipe);
        }
        printf("QNX_DOCTOR_HELLO_OK release=%s qtime_cycles=%lld\n",
               release[0] ? release : "unknown",
               _syspage_ptr ? (long long)_syspage_ptr->qtime.cycles_per_sec : -1LL);
    }

    return 0;
}