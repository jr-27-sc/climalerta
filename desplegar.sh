#!/usr/bin/env bash
# Publica ClimAlerta en tu cuenta de AWS. Pensado para correr en AWS CloudShell.
# Uso:  bash desplegar.sh
set -euo pipefail

# Usa la región de tu consola (CloudShell la define en AWS_REGION). Cuentas nuevas desde Perú: us-east-2.
REGION="${REGION:-${AWS_REGION:-us-east-2}}"
STACK="climalerta"
cd "$(dirname "$0")"

echo "== 1/4 Revisando tu cuenta de AWS (región $REGION)"
CUENTA=$(aws sts get-caller-identity --query Account --output text)
ARTEFACTOS="climalerta-artefactos-${CUENTA}-${REGION}"

echo "== 2/4 Preparando un bucket de S3 para subir el código"
if ! aws s3api head-bucket --bucket "$ARTEFACTOS" --region "$REGION" 2>/dev/null; then
  aws s3 mb "s3://$ARTEFACTOS" --region "$REGION"
fi
aws cloudformation package \
  --template-file template.yaml \
  --s3-bucket "$ARTEFACTOS" \
  --output-template-file empaquetado.yaml \
  --region "$REGION" > /dev/null

echo "== 3/4 Creando S3, Lambda y API Gateway (y permisos para Bedrock y Polly) con CloudFormation (tarda 1 a 3 minutos)"
aws cloudformation deploy \
  --template-file empaquetado.yaml \
  --stack-name "$STACK" \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND \
  --no-fail-on-empty-changeset \
  --region "$REGION"

salida() {
  aws cloudformation describe-stacks --stack-name "$STACK" --region "$REGION" \
    --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text
}
DATOS=$(salida DatosBucketName)
URL=$(salida UrlDemo)

echo "== 4/4 Subiendo los datos de prueba a S3"
aws s3 cp datos/ "s3://$DATOS/datos/" --recursive --region "$REGION"

echo
echo "Listo. Tu demo está en:"
echo "  $URL"
echo "Ábrela en el navegador. Si ves 'Internal Server Error', espera 30 segundos y recarga."
