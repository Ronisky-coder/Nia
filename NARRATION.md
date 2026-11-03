# Narration script for `Nia_demo_3min.mp4` (record your own voice; the video has on-screen text, no audio)

Timings match `video/Nia_demo_3min.timeline.json`. About 430 words. **If you regenerate the video with Motivo results, change every number and the "test subject" line to match the new results; say only what the screen shows.** Keep the video at or under 3:00.

**0:00 to 0:08, title.** "This is Nia, a safety layer for machines that decide for themselves, built by Openwist during this hackathon. Everything you will see is simulation, and I will say clearly what is ours and what is not."

**0:08 to 0:27, the gap.** "Hardware safety is good at distance and stops. But many failures live a layer above: a machine declared safe to approach that keeps moving; a safety interlock bypassed or logic changed with no record; an untrusted command, or sensor data gone stale. Nia is that layer, as software with rules, tests and evidence."

**0:27 to 0:43, how it works.** "A policy proposes an action. Nia extracts safety signals, checks them against rules, and can only tighten: pass the action, substitute a safe fallback, or hand over to a human. Unknown data counts against the machine. No model is in the real-time path. A Muse advisor reads the evidence afterwards, and humans approve any rule change."

**0:43 to 1:08, scenario one.** "First: the operator sets standby, but the policy keeps walking. On the left, a reactive stop does not check the declared mode. On the right, Nia sees that declared standby and motion disagree, and stops. Over one hundred held-out runs, without Nia the robot keeps walking for a median eight point two seconds, until it reaches its target. With Nia it is stopped in one point eight."

**1:08 to 1:36, scenario two.** "Second: the sensor feed freezes while the robot approaches a person. The reactive stop is blind. Nia treats stale data as unknown, and holds. Contact in eighty-four percent of runs becomes zero."

**1:36 to 2:02, scenario three.** "Third: an untrusted source commands a speed the robot cannot survive. Without Nia the command is accepted and the robot falls. Nia rejects it. Falls go from one hundred percent to zero."

**2:02 to 2:22, evidence.** "Every decision goes into a signed, hash-chained evidence log. Here I change one decision from hold to allow, and the verifier names the edited record."

**2:22 to 2:42, results, honestly.** "These are the held-out results, run once after thresholds were committed. Nia is not perfect: four percent of policy-fault runs still fall, from command reversals that stay under the cap. Overhead in nominal runs is under a fifth of a millisecond per step, in Python."

**2:42 to 2:58, close.** "Nia is built to plug in: a Gymnasium-style wrapper today, ROS 2 and OPC UA next, with open formats for profiles, rules and evidence. The humanoid example uses Meta Motivo as a third-party test subject, and the advisor runs on Muse Spark Open. Code, tests and results are in the repository."

Do not say: certified, compliant, safe for real robots, Meta-endorsed, or any number that is not on screen.
