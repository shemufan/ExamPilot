import { readFile, writeFile } from "node:fs/promises";
import openapiTS, { astToString } from "openapi-typescript";
import prettier from "prettier";
import ts from "typescript";

function jsonValueNode(schema) {
  const factory = ts.factory;
  if (schema.$ref) return factory.createTypeReferenceNode("JsonValue");
  if (schema.anyOf)
    return factory.createUnionTypeNode(schema.anyOf.map(jsonValueNode));
  if (schema.type === "null")
    return factory.createLiteralTypeNode(factory.createNull());
  if (schema.type === "array")
    return factory.createArrayTypeNode(jsonValueNode(schema.items));
  if (schema.type === "object") {
    return factory.createTypeLiteralNode([
      factory.createIndexSignature(
        undefined,
        [
          factory.createParameterDeclaration(
            undefined,
            undefined,
            "key",
            undefined,
            factory.createKeywordTypeNode(ts.SyntaxKind.StringKeyword),
            undefined,
          ),
        ],
        jsonValueNode(schema.additionalProperties),
      ),
    ]);
  }
  const keyword = {
    string: ts.SyntaxKind.StringKeyword,
    boolean: ts.SyntaxKind.BooleanKeyword,
    number: ts.SyntaxKind.NumberKeyword,
  }[schema.type];
  if (!keyword) throw new Error("Unsupported JsonValue schema branch");
  return factory.createKeywordTypeNode(keyword);
}

const source = new URL("../../contracts/openapi.yaml", import.meta.url);
const target = new URL("../src/types/api.generated.ts", import.meta.url);
let jsonValueAlias;
const ast = await openapiTS(source, {
  transform(schema, metadata) {
    if (metadata.path === "#/components/schemas/JsonValue") {
      jsonValueAlias = ts.factory.createTypeAliasDeclaration(
        [ts.factory.createModifier(ts.SyntaxKind.ExportKeyword)],
        "JsonValue",
        undefined,
        jsonValueNode(schema),
      );
      return ts.factory.createTypeReferenceNode("JsonValue");
    }
  },
});
if (!jsonValueAlias) throw new Error("JsonValue contract was not found");
ast.push(jsonValueAlias);
const rendered = await prettier.format(astToString(ast), {
  parser: "typescript",
});

if (process.argv.includes("--check")) {
  const current = await readFile(target, "utf8");
  if (current.replaceAll("\r\n", "\n") !== rendered)
    throw new Error("Generated TypeScript differs; run contracts:generate");
} else {
  await writeFile(target, rendered, "utf8");
}
