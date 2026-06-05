import KnowledgeWorkspace from "./KnowledgeWorkspace";

export default function PersonalKnowledgePage() {
    return (
        <div className="knowledge-workspace-force-light h-screen bg-background-main text-foreground">
            <KnowledgeWorkspace mode="personal" />
        </div>
    );
}
