import Joi from "joi";
import {
  generateErrorMessage,
  generateValidationErrorMessage,
} from "./responseMessage.utils.js";

type FieldKey<T extends object> = Extract<keyof T, string>;

type ArrayFieldValidationRule<T extends object> =
  | {
      type: "UNIQUE";
      field: FieldKey<T>;
      label?: string;
    }
  | {
      type: "ONLY_ONE_TRUE";
      field: FieldKey<T>;
      label?: string;
    }
  | {
      type: "REQUIRED_WHEN";
      whenField: FieldKey<T>;
      whenValue: string | string[];
      matchMode?: "EQUALS" | "INCLUDES";
      requiredFields: {
        field: FieldKey<T>;
        label?: string;
      }[];
    };
const baseString = (label: string, min?: number, max = 255) => {
  let schema = Joi.string().trim().max(max);

  if (min !== undefined) {
    schema = schema.min(min);
  }

  return schema.messages({
    "string.base": generateValidationErrorMessage("STRING", label),
    "string.max": generateValidationErrorMessage(
      "STRING_MAX",
      label,
      String(max),
    ),
    ...(min !== undefined && {
      "string.min": generateValidationErrorMessage(
        "STRING_MIN",
        label,
        String(min),
      ),
    }),
    "any.required": generateValidationErrorMessage("REQUIRED", label),
  });
};

export const strRequired = (label: string, min = 1, max = 255) =>
  baseString(label, min, max).required();

export const strOptional = (label: string, max = 255) =>
  baseString(label, undefined, max).optional().allow(null, "");
const baseBoolean = (
  label: string,
  options?: {
    required?: boolean;
    defaultValue?: boolean;
  },
) => {
  let schema = Joi.boolean();

  if (options?.required) {
    schema = schema.required();
  } else {
    schema = schema.optional();
  }

  if (options?.defaultValue !== undefined) {
    schema = schema.default(options.defaultValue);
  }

  return schema.messages({
    "boolean.base": generateValidationErrorMessage("BOOLEAN", label),
    ...(options?.required && {
      "any.required": generateValidationErrorMessage("REQUIRED", label),
    }),
  });
};

export const boolRequired = (label: string, defaultValue: boolean = false) =>
  baseBoolean(label, {
    required: true,
    defaultValue,
  });

export const boolOptional = (label: string, defaultValue: boolean = false) =>
  baseBoolean(label, {
    defaultValue,
  });

export const boolNullableOptional = (label: string) =>
  baseBoolean(label).allow(null);

export const boolWithFalseDefault = (label: string) =>
  baseBoolean(label, { defaultValue: false });

const baseArray = <T extends object = object>(
  label: string,
  itemSchema: Joi.Schema,
  options?: {
    min?: number;
    required?: boolean;
    validations?: ArrayFieldValidationRule<T>[];
  },
) => {
  let schema = Joi.array().items(itemSchema);

  if (options?.min !== undefined) {
    schema = schema.min(options.min);
  }

  if (options?.required) {
    schema = schema.required();
  } else {
    schema = schema.optional();
  }

  if (options?.validations?.length) {
    schema = schema.custom((value, helpers) => {
      if (!Array.isArray(value)) return value;

      for (const validation of options.validations ?? []) {
        if (validation.type === "UNIQUE") {
          const values = value
            .map((item: T) => item?.[validation.field])
            .filter(
              (fieldValue) =>
                fieldValue !== undefined &&
                fieldValue !== null &&
                fieldValue !== "",
            );

          const duplicateValue = values.find(
            (fieldValue, index) => values.indexOf(fieldValue) !== index,
          );

          if (duplicateValue) {
            return helpers.message({
              custom: generateErrorMessage(
                "DUPLICATE_ITEM",
                validation.label ?? validation.field,
              ),
            });
          }
        }

        if (validation.type === "ONLY_ONE_TRUE") {
          const values = value
            .map((item: T) => item?.[validation.field])
            .filter(
              (fieldValue) =>
                fieldValue !== undefined &&
                fieldValue !== null &&
                fieldValue !== "",
            );

          const trueCount = values.filter(
            (fieldValue) => fieldValue === true,
          ).length;

          if (trueCount > 1) {
            return helpers.message({
              custom: `Only one ${validation.label ?? validation.field} can be marked as true`,
            });
          }
        }

        if (validation.type === "REQUIRED_WHEN") {
          for (const [index, item] of (value as T[]).entries()) {
            const currentValue = String(
              item?.[validation.whenField] ?? "",
            ).toUpperCase();

            const expectedValues = Array.isArray(validation.whenValue)
              ? validation.whenValue.map((val) => val.toUpperCase())
              : [validation.whenValue.toUpperCase()];

            const isMatched =
              validation.matchMode === "EQUALS"
                ? expectedValues.includes(currentValue)
                : expectedValues.some((expectedValue) =>
                    currentValue.includes(expectedValue),
                  );

            if (!isMatched) continue;

            const missingField = validation.requiredFields.find(({ field }) => {
              const fieldValue = item?.[field];

              return (
                fieldValue === undefined ||
                fieldValue === null ||
                String(fieldValue).trim() === ""
              );
            });

            if (missingField) {
              return helpers.message({
                custom: `${label} ${index + 1}: ${generateValidationErrorMessage(
                  "REQUIRED",
                  missingField.label ?? missingField.field,
                )}`,
              });
            }
          }
        }
      }

      return value;
    });
  }

  return schema.messages({
    "array.base": generateValidationErrorMessage("ARRAY", label),
    ...(options?.min !== undefined && {
      "array.min": generateValidationErrorMessage(
        "MIN",
        label,
        String(options.min),
      ),
    }),
    ...(options?.required && {
      "any.required": generateValidationErrorMessage("REQUIRED", label),
    }),
  });
};

export const arrayRequired = <T extends object = object>(
  label: string,
  itemSchema: Joi.Schema,
  validations?: ArrayFieldValidationRule<T>[],
  min = 1,
) =>
  baseArray<T>(label, itemSchema, {
    min,
    required: true,
    validations,
  });

export const arrayOptional = <T extends object = object>(
  label: string,
  itemSchema: Joi.Schema,
  validations?: ArrayFieldValidationRule<T>[],
) =>
  baseArray<T>(label, itemSchema, {
    required: false,
    validations,
  });

const baseEnum = <T extends Record<string, string>>(
  label: string,
  enumObj: T,
) =>
  Joi.string()
    .valid(...(Object.values(enumObj) as string[]))
    .messages({
      "any.required": generateValidationErrorMessage("REQUIRED", label),
      "string.base": generateValidationErrorMessage("STRING", label),
      "any.only": generateValidationErrorMessage(
        "VALID_ENUM",
        label,
        `[${Object.values(enumObj).join(", ")}]`,
      ),
    });

export const enumRequired = <T extends Record<string, string>>(
  label: string,
  enumObj: T,
) => baseEnum(label, enumObj).required();

export const enumOptional = <T extends Record<string, string>>(
  label: string,
  enumObj: T,
) => baseEnum(label, enumObj).optional().empty().allow(null);

const baseInt = (label: string, min = 0, max?: number | Joi.Reference) => {
  let schema = Joi.number().integer().min(min);

  if (max !== undefined) {
    schema = schema.max(max);
  }

  return schema.messages({
    "number.base": generateValidationErrorMessage("NUMBER", label),
    "number.integer": generateValidationErrorMessage("INTEGER", label),
    "number.min": generateValidationErrorMessage(
      "MIN_VALUE",
      label,
      String(min),
    ),
    "number.max": generateValidationErrorMessage("MAX_VALUE", label),
    "any.required": generateValidationErrorMessage("REQUIRED", label),
  });
};

export const intRequired = (
  label: string,
  min = 0,
  max?: number | Joi.Reference,
) => baseInt(label, min, max).required();

export const intOptional = (
  label: string,
  min = 0,
  max?: number | Joi.Reference,
) => baseInt(label, min, max).optional();

const baseId = (label: string) =>
  Joi.number()
    .integer()
    .positive()
    .messages({
      "number.base": generateValidationErrorMessage("NUMBER", label),
      "number.integer": generateValidationErrorMessage("INTEGER", label),
      "number.positive": generateValidationErrorMessage("POSITIVE", label),
      "any.required": generateValidationErrorMessage("REQUIRED", label),
    });

export const idRequired = (label: string) => baseId(label).required();

export const idOptional = (label: string) =>
  baseId(label).allow(null).optional();
