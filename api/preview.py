from research_ui.server import WorkspaceHandler, preview


class handler(WorkspaceHandler):
    def do_POST(self):
        self.handle_json_post(preview)
