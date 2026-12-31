# SE sudden stops

Compare an unpacked 0.15.0 or RC1 core to the unpacked 0.16.0 core.
The paired XML hashes are in stock-fsmp/ROUTE-PINS.json. Compile
`test/cpp/fsmp_spring_response.cpp` as a console program with Bullet 3.25
(BulletDynamics, BulletCollision and LinearMath). Run the comparison from
the repository root with Python and NumPy.

```text
python -B development/claw/test/python/integration/settling_016.py PROBE BEFORE AFTER
```

The main links use horizontal damping of 0.90 for male abdomen and both
breasts, 0.85 for female upper abdomen and 0.80 for lower abdomen. The
upper abdomen spring changes from 13/15 to 15/17. Both secondary links
retain damping of 0.65 even where horizontal stiffness is zero. All
vertical terms, travel limits, mass, body drag and rest offsets are unchanged.

Apply initial velocity to the dynamic bodies with fixed anchors. Isolate
one axis at a time with no gravity or rotation. Use 16 solver iterations,
a 1/60 s step cap and the residual step above 1/300 s, matching the local
FSMP configuration at stable frame rates. A separate vertical replay uses
gravity and compares all six seconds of samples at 60, 90 and 120 Hz.

The JSON reports candidate / RC1 ratios for each dynamic body. Its 1,620
comparisons cover nine body and installer combinations, two axes, six
signed velocities and 15 rates. Peak displacement retained at least 77.6%
of the original. From 250 ms onward, peak residuals fell by at least 5.3%
and the L2 norm fell by at least 19%. The last excursion beyond 0.002 game
units occurred earlier in each comparison.

These are controlled solver results. Live turns contain animation, scale,
rotation and moving anchors. The in-game check reads actual constraints
and motion in the third-person model. Sparse game samples cannot measure
the same stop or establish a visual preference.
