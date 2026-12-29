/* Smoke test: prints its pid and arguments. usage: hello [args...] */
#include <stdio.h>
#include <unistd.h>

int main(int argc, char **argv)
{
    printf("hello from pid %d:", (int)getpid());
    for (int i = 1; i < argc; i++)
        printf(" %s", argv[i]);
    printf(" OK\n");
    return 0;
}
