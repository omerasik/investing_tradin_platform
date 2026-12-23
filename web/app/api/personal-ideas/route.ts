import { revisionRoute } from "../../revision-route";

export const POST = revisionRoute({ path: "/personal-ideas", idName: "idea_id", noun: "idea" });
