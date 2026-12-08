{
  description = "Cicada Local — offline meeting transcription dev shell";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-24.11";

  outputs = { self, nixpkgs }:
    let
      systems = [ "x86_64-linux" "aarch64-linux" "x86_64-darwin" "aarch64-darwin" ];
      forAll = f: nixpkgs.lib.genAttrs systems (system: f nixpkgs.legacyPackages.${system});
    in {
      devShells = forAll (pkgs: {
        default = pkgs.mkShell {
          buildInputs = with pkgs; [
            python311
            python311Packages.pip
            python311Packages.virtualenv
            ffmpeg
            libsndfile
            ollama
            git
          ];
          shellHook = ''
            if [ ! -d .venv ]; then
              python -m venv .venv
            fi
            source .venv/bin/activate
            echo "cicada: python $(python --version | cut -d' ' -f2) · ollama $(command -v ollama >/dev/null && echo ready || echo missing)"
            echo "run: pip install -e '.[dev]' && pytest"
          '';
        };
      });
    };
}
