import { createHash } from 'crypto';
import { Request } from 'express';
import { Injectable, UnauthorizedException } from '@nestjs/common';
import { PassportStrategy } from '@nestjs/passport';
import { ExtractJwt, Strategy } from 'passport-jwt';
import { ConfigService } from '@nestjs/config';
import { InjectRepository } from '@nestjs/typeorm';
import { Repository } from 'typeorm';
import { User } from '../users/entities/user.entity';

interface JwtPayload {
  sub: string;
  credentialVersion: string;
  email: string;
  role: string;
}

@Injectable()
export class JwtStrategy extends PassportStrategy(Strategy) {
  constructor(
    private readonly configService: ConfigService,
    @InjectRepository(User)
    private readonly userRepository: Repository<User>,
  ) {
    super({
      jwtFromRequest: ExtractJwt.fromExtractors([
        ExtractJwt.fromAuthHeaderAsBearerToken(),
        (req: Request) => req.headers.cookie?.split(';').map(value => value.trim()).find(value => value.startsWith('fedhealth_session='))?.slice('fedhealth_session='.length) || null,
      ]),
      ignoreExpiration: false,
      secretOrKey: configService.getOrThrow<string>('JWT_SECRET'),
    });
  }

  async validate(payload: JwtPayload) {
    const user = await this.userRepository.findOne({
      where: { id: payload.sub },
    });

    if (!user || !user.isActive || payload.credentialVersion !== createHash("sha256").update(user.passwordHash).digest("hex")) {
      throw new UnauthorizedException('Invalid or deactivated account');
    }

    return {
      id: user.id,
      email: user.email,
      role: user.role,
      hospitalId: user.hospitalId,
    };
  }
}
