import { revisionRoute } from "../../revision-route";

export const POST = revisionRoute({ path: "/personal-trade-journal", idName: "trade_id", noun: "journal" });
