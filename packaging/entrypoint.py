"""Entry point for maintenance, the panel and its host-scoped service."""
import sys


def main():
    action = sys.argv.pop(1) if len(sys.argv)>1 else "setup"
    if action=="setup":
        from clients.setup import main as start
    elif action=="configure":
        from clients.caa.configure import main as start
    elif action=="panel":
        from clients.panel.__main__ import main as start
    elif action=="service":
        from ai_cad.bootstrap.service import main as start
    elif action=="verify":
        from clients.panel.__main__ import Panel, tk
        root = tk.Tk()
        root.withdraw()
        try:
            Panel(root, 0, connect_service=False)
            root.update_idletasks()
        finally:
            root.destroy()
        from ai_cad import _assets
        from ai_cad.workflow.nodes.steering_wheel.armature import template
        from ai_cad.domain.steering_wheel.flow import ordered_steps
        from ai_cad.workflow.nodes.steering_wheel.catia import cad_execution, resources
        from ai_cad.bootstrap.armature import Stage
        if (len(ordered_steps(template()))!=23 or not _assets.read("skill")
                or not callable(cad_execution.execute) or not callable(Stage.run)):
            raise RuntimeError("Invalid release")
        for name in ("section9_profile.json","section_pair_profiles.json","reference_rim_bridges.json"):
            resources.data(cad_execution.__package__,name)
        resources.data("ai_cad.domain.steering_wheel","checks.json")
        return
    else:
        raise ValueError("Unknown mode")
    start()


if __name__=="__main__":
    main()
