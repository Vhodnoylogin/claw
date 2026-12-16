"""Reuse the admitted executor's exact full ACK for each CLAW wayfinding transition."""

from copy import deepcopy
import time

from private_right_driver import public_frame


class CaseDriver:
    def __init__(self, session, guarded_call):
        self.session = session
        self.state = session.state
        self.guarded_call = guarded_call

    def tool(self, name, args, deadline):
        remaining = deadline-time.monotonic()
        if (name!='driver' or remaining<=0 or self.state.get('focusInputPaused') is True or
                self.state.get('inputBackend')!='driver' or self.state.get('driverBackend')!='file'):
            raise ValueError('Exact owned file-driver access is unavailable')
        return self.guarded_call(name,args,timeout=min(1.5,remaining),deadline=deadline)

    def log(self, *args, **kwargs):
        return self.session.log(*args, **kwargs)

    def control(self, deadline, driver):
        from skyrim_autotest.vr_control import Control
        controller=Control(self,deadline=deadline)
        if driver is not None:
            controller.driver=driver
        return controller

    def verify(self, frame, expected):
        live=self.state['hardwareFrame']
        publication=live['_publication']
        if (public_frame(live)!=frame or expected['owner']!=self.state['hardwareOwner'] or
                publication['owner']!=expected['owner'] or publication['command']!=expected['command'] or
                publication['sequence']<expected['sequence'] or publication['publishedTickMs']<expected['publishedTickMs']):
            raise ValueError('Exact acknowledged command no longer owns the same controller frame')

    def publish(self, frame, duration, deadline, prior, driver):
        # The stock waiter owns the new command. It only reads status while the
        # normal executor heartbeat can advance the same command's sequence.
        controller=self.control(deadline,driver)
        controller.latest=deepcopy(prior)
        proof=controller.publish(frame,duration)
        accepted=proof['acknowledgedPublication']
        self.verify(frame,accepted)
        return proof['initialPublication'],accepted

    def confirm(self, expected, driver, deadline):
        frame=public_frame(self.state['hardwareFrame'])
        self.verify(frame,expected)
        controller=self.control(deadline,driver)
        proof=controller.observe_neutral(expected['owner'],expected['command'])
        accepted=proof['acknowledgedPublication']
        if accepted['sequence']<expected['sequence'] or accepted['publishedTickMs']<expected['publishedTickMs']:
            raise ValueError('The full ACK is from an earlier command publication')
        self.verify(frame,accepted)
        return accepted,proof['driverReceipt']
