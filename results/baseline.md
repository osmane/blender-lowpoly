# Phase 0B Blender Decimate Baseline

Profile: **full**. Overall status: **passed**.

| Model | Method | Requested ratio | Triangles | Achieved ratio | Fwd sampled max | Bwd sampled max | Volume drift | Runtime (s) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| icosphere | collapse | 0.75 | 15360 | 0.7500 | 0.000340508 | 0.000339163 | 9.45288e-05 | 0.056925 |
| icosphere | collapse | 0.50 | 10240 | 0.5000 | 0.000494839 | 0.000500652 | 0.000251704 | 0.034344 |
| icosphere | collapse | 0.25 | 5120 | 0.2500 | 0.00104285 | 0.00104949 | 0.000699832 | 0.036785 |
| icosphere | collapse | 0.10 | 2048 | 0.1000 | 0.00274326 | 0.00274424 | 0.00214735 | 0.038432 |
| icosphere | planar | 0.75 | 15364 | 0.7502 | 0.00172195 | 0.00174229 | 0.000861865 | 1.328822 |
| icosphere | planar | 0.50 | 10222 | 0.4991 | 0.00304737 | 0.00298907 | 0.00174053 | 1.228125 |
| icosphere | planar | 0.25 | 5120 | 0.2500 | 0.00889556 | 0.00892325 | 0.00548896 | 1.218661 |
| icosphere | planar | 0.10 | 2050 | 0.1001 | 0.064332 | 0.0636884 | 0.0323986 | 1.206435 |
| beveled_cube | collapse | 0.75 | 80 | 0.7407 | 0.0290052 | 0.0293317 | 0.00789527 | 0.000604 |
| beveled_cube | collapse | 0.50 | 54 | 0.5000 | 0.0425636 | 0.042975 | 0.0388789 | 0.000593 |
| beveled_cube | collapse | 0.25 | 26 | 0.2407 | 0.0623364 | 0.0627196 | 0.110042 | 0.000580 |
| beveled_cube | collapse | 0.10 | 10 | 0.0926 | 0.461684 | 0.605392 | 0.203 | 0.000568 |
| beveled_cube | planar | 0.75 | 82 | 0.7593 | 0.070535 | 0.0697757 | 0.0434785 | 0.010332 |
| beveled_cube | planar | 0.50 | 56 | 0.5185 | 0.0760749 | 0.0760749 | 0.110956 | 0.009384 |
| beveled_cube | planar | 0.25 | 24 | 0.2222 | 0.0760769 | 0.0760769 | 0.169248 | 0.009969 |
| beveled_cube | planar | 0.10 | 12 | 0.1111 | 0.0760769 | 0.0760769 | 0.18959 | 0.008901 |
| organic_character | collapse | 0.75 | 960 | 0.7500 | 0.0041003 | 0.00419592 | 0.000811726 | 0.002465 |
| organic_character | collapse | 0.50 | 640 | 0.5000 | 0.00644821 | 0.00645668 | 0.00318095 | 0.002445 |
| organic_character | collapse | 0.25 | 320 | 0.2500 | 0.014828 | 0.0156124 | 0.00888097 | 0.002390 |
| organic_character | collapse | 0.10 | 128 | 0.1000 | 0.0337051 | 0.0327917 | 0.0252201 | 0.002393 |
| organic_character | planar | 0.75 | 958 | 0.7484 | 0.0148049 | 0.0145872 | 0.0042127 | 0.062667 |
| organic_character | planar | 0.50 | 638 | 0.4984 | 0.0394489 | 0.0395627 | 0.024223 | 0.061239 |
| organic_character | planar | 0.25 | 320 | 0.2500 | 0.108972 | 0.109452 | 0.0936714 | 0.056572 |
| organic_character | planar | 0.10 | 128 | 0.1000 | 0.22963 | 0.227998 | 0.286675 | 0.053481 |
| thin_walled_shell | collapse | 0.75 | 288 | 0.7500 | 1.07454e-07 | 1.68587e-07 | 3.73046e-08 | 0.001042 |
| thin_walled_shell | collapse | 0.50 | 192 | 0.5000 | 1.07454e-07 | 3.69912e-07 | 3.73046e-08 | 0.001319 |
| thin_walled_shell | collapse | 0.25 | 96 | 0.2500 | 1.19254e-07 | 9.88292e-06 | 3.73046e-08 | 0.000927 |
| thin_walled_shell | collapse | 0.10 | 38 | 0.0990 | 1.20137e-07 | 3.68032e-07 | 3.73046e-08 | 0.001152 |
| thin_walled_shell | planar | 0.75 | 204 | 0.5312 | 1.07454e-07 | 3.81656e-07 | 3.73046e-08 | 0.019262 |
| thin_walled_shell | planar | 0.50 | 204 | 0.5312 | 1.07454e-07 | 3.81656e-07 | 3.73046e-08 | 0.018350 |
| thin_walled_shell | planar | 0.25 | 24 | 0.0625 | 1.19209e-07 | 3.81656e-07 | 3.73046e-08 | 0.019104 |
| thin_walled_shell | planar | 0.10 | 24 | 0.0625 | 1.19209e-07 | 3.81656e-07 | 3.73046e-08 | 0.019056 |
| static_prop | collapse | 0.75 | 960 | 0.7500 | 0.00356219 | 0.00354369 | 0.00122242 | 0.002553 |
| static_prop | collapse | 0.50 | 640 | 0.5000 | 0.00574862 | 0.00570451 | 0.00354548 | 0.002355 |
| static_prop | collapse | 0.25 | 320 | 0.2500 | 0.0115224 | 0.0114823 | 0.0103852 | 0.002448 |
| static_prop | collapse | 0.10 | 128 | 0.1000 | 0.0276554 | 0.0277593 | 0.0299417 | 0.002178 |
| static_prop | planar | 0.75 | 960 | 0.7500 | 0.0298445 | 0.0294489 | 0.0153517 | 0.065989 |
| static_prop | planar | 0.50 | 640 | 0.5000 | 0.0539864 | 0.0538833 | 0.051587 | 0.062053 |
| static_prop | planar | 0.25 | 320 | 0.2500 | 0.105951 | 0.106098 | 0.121032 | 0.060681 |
| static_prop | planar | 0.10 | 130 | 0.1016 | 0.293545 | 0.289477 | 0.406489 | 0.056509 |
| box_with_hole | preflight | — | — | — | — | — | — | — |
| bow_tie | preflight | — | — | — | — | — | — | — |

Distances are deterministic sampled measurements, not continuous Hausdorff guarantees.
Full-profile measurements are baseline evidence; they do not establish that a future method is better.
