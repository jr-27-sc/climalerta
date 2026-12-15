#!/usr/bin/env bash
# Borra todo lo que creó desplegar.sh, para que no quede nada cobrando.
# Hazlo SOLO cuando el jurado ya no necesite la demo (después del 17 de diciembre).
set -euo pipefail

# Usa la región de tu consola (CloudShell la define en AWS_REGION). Cuentas nuevas desde Perú: us-east-2.
REGION="${REGION:-${AWS_REGION:-us-east-2}}"
STACK="climalerta"
CUENTA=$(aws sts get-caller-identity --query Account --output text)
ARTEFACTOS="climalerta-artefactos-${CUENTA}-${REGION}"

DATOS=$(aws cloudformation describe-stacks --stack-name "$STACK" --region "$REGION" \
  --query "Stacks[0].Outputs[?OutputKey=='DatosBucketName'].OutputValue" --output text 2>/dev/null || true)

if [ -n "${DATOS:-}" ] && [ "$DATOS" != "None" ]; then
  echo "Vaciando el bucket de datos $DATOS"
  aws s3 rm "s3://$DATOS" --recursive --region "$REGION"
fi

echo "Borrando el stack $STACK (Lambda, API Gateway, bucket de datos y permisos)"
aws cloudformation delete-stack --stack-name "$STACK" --region "$REGION"
aws cloudformation wait stack-delete-complete --stack-name "$STACK" --region "$REGION"

if aws s3api head-bucket --bucket "$ARTEFACTOS" --region "$REGION" 2>/dev/null; then
  echo "Borrando el bucket de artefactos $ARTEFACTOS"
  aws s3 rb "s3://$ARTEFACTOS" --force --region "$REGION"
fi
echo "Todo borrado."
