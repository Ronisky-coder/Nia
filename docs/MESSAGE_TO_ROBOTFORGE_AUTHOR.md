# Draft message to the RobotForge author (edit, then send)

**Subject:** Interoperability: turning RobotForge specs into runtime safety limits (Nia)

Hi [name],

I'm Ronisky from Openwist, based in Nairobi. I built Nia, a run-time safety layer for robots (pip install nia-safety; Apache-2.0 / [your licence]), for the Meta hackathon too. I read RobotForge carefully and liked three things in particular: the model proposes and the validator decides, the explicit CHECKED / NOT CHECKED reporting, and the physics-based rover checks.

They fit together: RobotForge produces a validated spec before the robot exists, and Nia needs defensible limits when the robot runs. I've written a small converter that reads your spec JSON (the documented fields only, no code from RobotForge) and generates a Nia profile whose limits come from the physics (braking deceleration from motor torque, wheel and mass; tip-over angle; sensing budget), every number labelled derived, assumed or input, and anything that cannot be derived left out and listed. Docs: [link].

Would you be open to:
1. A quick look at whether I read your spec fields correctly (I'd rather get it right than guess)?
2. Linking to each other's projects as design-time and run-time companions?
3. Talking about a stable, versioned spec export so the bridge doesn't break when the schema changes?

Everything credits RobotForge as the source of the spec. Nothing I've done implies an endorsement from you, and I'm happy to change anything you're not comfortable with.

Thanks,
Ronisky Lodenyo
Openwist, openwist.com
