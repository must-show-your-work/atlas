{
  description = "atlas -- Lean 4 library";

  inputs = {
    shed.url = "github:must-show-your-work/shed";
    nixpkgs.follows = "shed/nixpkgs";
    flake-parts.follows = "shed/flake-parts";
  };

  nixConfig = {
    extra-substituters = [ "https://cache.garnix.io" ];
    extra-trusted-public-keys = [ "cache.garnix.io:CTFPyKSLcx5RMJKfLo5EEPUObbA78b0YQ2DTCJXqr9g=" ];
  };

  outputs = { self, nixpkgs, flake-parts, shed, ... } @ inputs:
    flake-parts.lib.mkFlake { inherit inputs; } {
      systems = [ "x86_64-linux" "aarch64-darwin" ];

      perSystem = { config, pkgs, system, ... }: {
        devShells.default = shed.lib.mkLeanShell {
          inherit pkgs system;
          name = "atlas lean shell";

          # `atlas serve` is a Flask app (annotation store + static viewer);
          # bring its Python interpreter + Flask into the devshell so the
          # serve command works out of the box. sqlite3 ships with the
          # stdlib so no extra dep there.
          extraPackages = [
            (pkgs.python3.withPackages (ps: [ ps.flask ]))
          ];

          # Toolchain manifest inherited from shed/lib/lean-toolchain-manifest.nix
          # (workspace-wide pin). Override `manifest = …` here if atlas needs to
          # lag/lead the rest of the workspace.
        };
      };
    };
}
