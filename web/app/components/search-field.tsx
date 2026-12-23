import React from "react";
import { FILTER_FIELD, FILTER_INPUT, FILTER_LABEL } from "./filter-bar";

export function SearchField({
  id = "search-query",
  name = "query",
  defaultValue = "",
  placeholder = "Search canonical symbol or ID...",
  label = "Search",
}: {
  id?: string;
  name?: string;
  defaultValue?: string;
  placeholder?: string;
  label?: string;
}) {
  return (
    <div className={`${FILTER_FIELD} w-full sm:w-65`}>
      <label htmlFor={id} className={FILTER_LABEL}>
        {label}
      </label>
      <input
        id={id}
        type="search"
        name={name}
        defaultValue={defaultValue}
        placeholder={placeholder}
        className={FILTER_INPUT}
        autoComplete="off"
        spellCheck="false"
      />
    </div>
  );
}
