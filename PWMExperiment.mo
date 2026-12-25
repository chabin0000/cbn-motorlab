model PWMExperiment "Fixed-duty runs of the Modelica Standard Library HBridge_DC_Drive example"
  parameter Real internalDuty(min=0.5, max=1) = 0.6
    "Original bridge PWM input; output duty fraction D = 2*internalDuty - 1"
    annotation(Evaluate=false);

  extends Modelica.Electrical.PowerConverters.Examples.DCDC.HBridge.HBridge_DC_Drive(
    f=1000,
    constantVoltage(V=100),
    dutyCycleTable(table=[0, internalDuty; 4, internalDuty]),
    torqueTable(table=[0, 0; 4, 0]),
    dcpmData(frictionParameters(PRef=100)));

  Modelica.Mechanics.Rotational.Sources.QuadraticSpeedDependentTorque fan(
    tau_nominal=-50, w_nominal=dcpmData.wNominal, TorqueDirection=false);

  output Real omega_rad_s = dcpm.wMechanical;
  output Real i_arm_A = dcpm.ia;
  output Real v_bridge_V = voltageSensor.v;
  output Real v_arm_V = dcpm.va;
  output Real motor_torque_Nm = dcpm.tauElectrical;
  output Real fan_torque_Nm = fan.tau;
  output Real pwm_on = if signalPWM.fire and not signalPWM.notFire then 1 else 0;

equation
  connect(dcpm.flange, fan.flange);
  annotation(uses(Modelica(version="4.1.0")),
    experiment(StartTime=0, StopTime=4, Interval=0.000025, Tolerance=1e-8));
end PWMExperiment;
