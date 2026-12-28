from pathlib import Path
import tempfile,subprocess,os
s=Path('kindle/WeatherStation.sh').read_text()
for mode in ['ok','offline','html','display','timer','eof','nocache','late','save','restart','lock','wifi','short','rotate','recover']:
 with tempfile.TemporaryDirectory(dir='.') as t:
    d=Path(t).resolve()
    def mock(name,body):
        f=d/name;f.write_text('#!/bin/sh\necho "'+name+' $*" >> calls\n'+body+'\n');f.chmod(0o755)
    mock('lipc-get-prop','case "$2" in wirelessEnable) if [ -f off ]; then echo 0; else echo 1; fi;; *) echo 82;; esac')
    mock('lipc-set-prop','''if [ "$3" = wirelessEnable ]; then
        if [ "$4" = 1 ]; then rm -f off; elif [ "$MODE" = wifi ]; then exit 1; else touch off; fi
    fi
    if [ "$MODE" = recover ] && [ "$3" = rtcWakeup ] && [ ! -f failed ]; then touch failed; exit 1; fi
    if [ "$MODE" = timer ] && [ "$3" = rtcWakeup ]; then exit 1; fi''')
    mock('sleep',':')
    mock('initctl','echo start/running')
    mock('fbink','case "$MODE $*" in display*weather-new*) exit 1;; esac')
    mock('date','if [ "$1" = +%s ]; then cat now; else echo date; fi')
    mock('mv','[ "$MODE" = save ] && exit 1; exec /bin/mv "$@"')
    mock('curl',r'''for output do :; done
case "$MODE" in offline|nocache) exit 1;; short) printf '\211PNG\r\n\032\nshort' > "$output";; html) echo html > "$output";; *) printf '\211PNG\r\n\032\nmockIENDabcd' > "$output";; esac''')
    mock('lipc-wait-event','''echo goingToScreenSaver
echo readyToSuspend 10
echo readyToSuspend 7
/bin/sleep 0.3
echo 7260 > now
if [ "$MODE" = late ]; then echo readyToSuspend 2; fi
echo wakeupFromSuspend 99
echo wakeupFromSuspend 99
[ "$MODE" = eof ] || echo outOfScreenSaver''')
    (d/'weather-server.txt').write_text('192.168.10.42')
    (d/'now').write_text('7200')
    if mode=='rotate':(d/'Auto-Wetter.log').write_text('x'*262140+'\n')
    if mode!='nocache':(d/'weather.png').write_text('old')
    if mode in ('lock','restart'):
        lock=d/'kindle-weather-auto.lock';lock.mkdir();(lock/'pid').write_text(str(os.getpid()) if mode=='lock' else '99999999')
    test=s.replace('/tmp/',str(d)+'/').replace('/mnt/us/',str(d)+'/').replace('/sbin/initctl','initctl').replace('/var/local/kmc/kindlehf/bin/fbink',str(d)+'/fbink')
    r=subprocess.run(['sh','-c',test],cwd=d,env=dict(os.environ,PATH=str(d)+':'+os.environ['PATH'],MODE=mode),timeout=4)
    if mode=='lock':
        assert r.returncode==1 and not (d/'calls').exists();print(mode,'OK');continue
    log=(d/'Auto-Wetter.log').read_text();calls=(d/'calls').read_text()
    if mode=='rotate':
        log=(d/'Auto-Wetter.log.old').read_text()+log
    if mode=='wifi':
        assert calls.count('wirelessEnable 0')==6 and 'WARNING' in log
    assert r.returncode==int(mode=='eof'),log
    assert calls.count('rtcWakeup 60')==(6 if mode=='timer' else 3 if mode=='recover' else 2),calls
    assert 'http://192.168.10.42:8088/weather.png?battery=82' in calls
    assert calls.count('curl ')==(6 if mode in ('offline','html','short','nocache') else 2),calls
    assert ('rtcWakeup failed' in log)==(mode=='timer')
    assert ('rtcWakeup 15' in calls)==(mode=='late')
    assert 'load screensaver' in calls and 'initctl start statusbar' in calls and 'battery=82' in calls
    assert not (d/'kindle-weather-auto.lock').exists()
    if mode in ('offline','html','short','display','save','nocache'):
        assert 'Image updated' not in log
        if mode!='nocache':assert (d/'weather.png').read_text()=='old'
    else:assert log.count('Image updated')==2,log
    print(mode,'OK')
