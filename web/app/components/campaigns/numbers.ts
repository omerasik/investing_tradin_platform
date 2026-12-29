/** A count with the thousands apart. The server counted; this only writes it. */
export const formatCount = (value: number): string => (Number.isFinite(value) ? Math.round(value).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ",") : "Not available");
