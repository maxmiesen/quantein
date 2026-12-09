from research_ui.server import WorkspaceHandler, workspace


class handler(WorkspaceHandler):
    def do_GET(self):
        self.handle_api(lambda: workspace(hosted=True))
