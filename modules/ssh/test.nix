{ pkgs, nixpkgs, home-manager }:

let
  lib = pkgs.lib;
  evaluate = ssh: (home-manager.lib.homeManagerConfiguration {
    inherit pkgs;
    modules = [
      ./default.nix
      {
        home = { username = "person"; homeDirectory = "/Users/person"; stateVersion = "26.05"; };
        dnix.ssh = { tailnet = "example.ts.net"; } // ssh;
      }
    ];
  }).config;

  hosts = {
    box = { tailscale = "box"; lan = "192.168.1.5"; user = "alice"; };
    plain = { tailscale = "plain"; lan = "192.168.1.6"; user = "alice"; mux = false; };
  };
  guests.web = { tailscale = "web"; service = "svc"; admin = "root"; };
  settings = c: c.programs.ssh.settings;
  entry = c: name: (settings c).${name}.data;

  on = evaluate { enable = true; inherit hosts; };
  keyed = evaluate { enable = true; inherit guests; identityFile = "~/.ssh/id"; };
  keyless = evaluate { enable = true; inherit guests; };
  github = evaluate { enable = true; githubOver443 = true; };
  agent = evaluate { enable = true; agentSocket = "/run/agent.sock"; };
  off = evaluate { };

  cases = {
    "a host's ProxyCommand ends in the helper, the tailnet name and the lan address" =
      lib.hasSuffix "ssh-fallback-helper box.example.ts.net 192.168.1.5 22" (entry on "box").ProxyCommand;
    "a host with mux has ControlMaster and one without drops it" =
      (entry on "box").ControlMaster == "auto" && !((entry on "plain") ? ControlMaster);
    "a guest gives its service and admin routes only when identityFile is set" =
      (settings keyed) ? web && (settings keyed) ? "web-admin" && !((settings keyless) ? web) && !((settings keyless) ? "web-admin");
    "github.com appears only with githubOver443" =
      (settings github) ? "github.com" && !((settings on) ? "github.com");
    "agentSocket gives a quoted IdentityAgent and SSH_AUTH_SOCK" =
      (entry agent "*").IdentityAgent == ''"/run/agent.sock"'' && agent.home.sessionVariables.SSH_AUTH_SOCK == "/run/agent.sock";
    "without agentSocket there is no IdentityAgent and no SSH_AUTH_SOCK" =
      !((entry on "*") ? IdentityAgent) && !(on.home.sessionVariables ? SSH_AUTH_SOCK);
    "off sets nothing" = !off.programs.ssh.enable && !(off.home.activation ? sshSocketsDir);
  };
  failed = lib.attrNames (lib.filterAttrs (_: ok: !ok) cases);
in
pkgs.runCommand "ssh" { nativeBuildInputs = [ pkgs.bash ]; } (
  if failed == [ ] then ''
    bash -n ${./fallback-helper.sh}
    echo ${lib.escapeShellArg "${toString (lib.length (lib.attrNames cases))} cases"} | tee $out
  ''
  else "echo ${lib.escapeShellArg "failed: ${lib.concatStringsSep "; " failed}"} >&2; exit 1"
)
