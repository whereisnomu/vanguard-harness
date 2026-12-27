"use strict";

const { loopbackURL } = require("./origin.cjs");

const MAX_ACTIONS = 16;
const MAX_WAIT_MS = 5000;
const string = (maxLength, minLength = 1) => ({ type: "string", minLength, maxLength });
const name = string(256);
const url = string(4096);
const value = string(4096, 0);
const timeoutMs = { type: "integer", minimum: 1, maximum: MAX_WAIT_MS };
const dimension = (minimum, maximum) => ({ type: "integer", minimum, maximum });
const keyboardKey = {
  type: "string", enum: ["Tab", "Shift+Tab", "Enter", "Space", "ArrowUp", "ArrowDown",
    "ArrowLeft", "ArrowRight", "Escape"],
};

function variant(action, fields = {}, optional = {}) {
  return {
    type: "object",
    properties: { action: { const: action }, ...fields, ...optional },
    required: ["action", ...Object.keys(fields)],
    additionalProperties: false,
  };
}

const variants = [
  variant("navigate", { url }),
  variant("inspect"),
  variant("click", { role: string(64), name }),
  variant("fill", { label: name, value }),
  variant("fill", { placeholder: name, value }),
  variant("select", { label: name, value }),
  variant("check", { label: name }),
  variant("wait", { text: name }, { timeoutMs }),
  variant("wait", { url }, { timeoutMs }),
  variant("keyboard", { key: keyboardKey }),
  variant("viewport", { width: dimension(320, 2560), height: dimension(240, 1600) }),
  variant("screenshot", {}, { format: { type: "string", enum: ["jpeg", "png"] } }),
];

const inputSchema = {
  type: "object",
  properties: {
    actions: { type: "array", minItems: 1, maxItems: MAX_ACTIONS, items: { oneOf: variants } },
  },
  required: ["actions"],
  additionalProperties: false,
};

function isObject(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function validStep(step) {
  if (!isObject(step)) return false;
  return variants.some(({ properties, required }) =>
    required.every((key) => Object.hasOwn(step, key))
    && Object.entries(step).every(([key, field]) => {
      if (!Object.hasOwn(properties, key)) return false;
      if (key === "action") return field === properties.action.const;
      if (key === "url") return Boolean(loopbackURL(field));
      const rule = properties[key];
      if (rule.enum) return rule.enum.includes(field);
      if (rule.type === "integer") {
        return Number.isInteger(field) && field >= rule.minimum && field <= rule.maximum;
      }
      return typeof field === "string" && field.length >= rule.minLength
        && field.length <= rule.maxLength;
    }));
}

module.exports = { inputSchema, isObject, validStep, MAX_ACTIONS };
