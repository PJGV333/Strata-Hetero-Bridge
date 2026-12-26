// Proxy for desktop smoothness: at 60 Hz, wake up and copy one 2560x1440x4 frame in RAM (what a compositor on the iGPU shares with the engine).
// Prints one line per second: epoch, frames that ended after the next refresh, worst frame time (ms). It does not measure the real compositor.
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
static double now(clockid_t c){struct timespec t;clock_gettime(c,&t);return t.tv_sec*1e3+t.tv_nsec/1e6;}
int main(void){
    const size_t N=2560u*1440u*4u; char*a=malloc(N),*b=malloc(N); memset(a,1,N); memset(b,2,N);
    const double P=1000.0/60; double next=now(CLOCK_MONOTONIC)+P,worst=0; int late=0,n=0;
    for(;;){
        struct timespec t={(time_t)(next/1e3),(long)((next-1e3*(time_t)(next/1e3))*1e6)};
        clock_nanosleep(CLOCK_MONOTONIC,TIMER_ABSTIME,&t,NULL);
        memcpy(n&1?a:b,n&1?b:a,N); __asm__ volatile("":::"memory");
        double d=now(CLOCK_MONOTONIC)-next; if(d>worst)worst=d; if(d>P)late++;
        next+=P; if(d>P) next+=P*(int)(d/P);
        if(++n%60==0){printf("%.3f %d %.2f\n",now(CLOCK_REALTIME)/1e3,late,worst);fflush(stdout);late=0;worst=0;}
    }
}
