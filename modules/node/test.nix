{ pkgs }:

let
  hook = import ./gpu/allocate.nix {
    inherit pkgs;
    vms = [ 100 101 ];
    hostpci = "0000:01:00,pcie=1,x-vga=1";
  };
  idleCheck = pkgs.writeShellApplication {
    name = "pve-idle-check";
    runtimeInputs = [ pkgs.coreutils pkgs.findutils pkgs.gawk pkgs.gnugrep pkgs.gnused ];
    bashOptions = [ "nounset" "pipefail" "errexit" ];
    text = builtins.readFile ./idle/check;
  };
in
pkgs.runCommand "node" { nativeBuildInputs = [ pkgs.perl pkgs.gnused pkgs.gnugrep pkgs.coreutils pkgs.gawk ]; } ''
  ${pkgs.bash}/bin/bash ${./gpu/test.sh} ${hook} | tee $out
  ${pkgs.bash}/bin/bash ${./idle/test.sh} ${idleCheck}/bin/pve-idle-check | tee -a $out
  ${pkgs.bash}/bin/bash ${./trim/test.sh} ${./trim/run} | tee -a $out
  ${pkgs.bash}/bin/bash ${./health/test.sh} ${./health/report} | tee -a $out
''
