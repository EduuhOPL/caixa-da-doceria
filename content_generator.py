from utils import logger
import random

TEMPLATES = [
    '🔥 {title}! Apenas R$ {price:.2f}! Corre pro link: {aff_link} #MercadoLivre #Afiliados',
    'Olha essa {category}! {title} por R$ {price:.2f}. Compre agora: {aff_link} #Oferta',
    'Top em {category}: {title} R$ {price:.2f}! {aff_link} #MLAfiliados',
    'Não perca! {title} em promoção R$ {price:.2f} {aff_link}',
]

def generate_post(product):
    try:
        template = random.choice(TEMPLATES)
        post = template.format(**product, category=product['category'])
        return {'caption': post, 'image_url': product['image_url']}
    except Exception as e:
        logger.error(f'Error generating post: {e}')
        return None
