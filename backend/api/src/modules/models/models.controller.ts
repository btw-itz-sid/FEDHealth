import { Body, Controller, Get, Post, Param, ParseUUIDPipe, Query, Req, UseGuards } from '@nestjs/common';
import { IsBoolean, IsString, MaxLength, MinLength } from 'class-validator';
import { Transform } from 'class-transformer';
import { ResearchWorkspaceGuard } from '../../config/research-access';
import { Request } from 'express';
import { ApiTags, ApiOperation, ApiCookieAuth, ApiQuery } from '@nestjs/swagger';
import { ModelsService } from './models.service';
import { JwtAuthGuard } from '../auth/guards/jwt-auth.guard';
import { RolesGuard, Roles } from '../auth/guards/roles.guard';
import { UserRole } from '../users/entities/user.entity';
import { ModelStatus } from './entities/ml-model.entity';

class ApproveModelDto {
  @Transform(({ value }) => typeof value === 'string' ? value.trim() : value)
  @IsString() @MinLength(10) @MaxLength(1000) reason: string;
}

class ReleaseModelDto extends ApproveModelDto {
  @IsBoolean() released: boolean;
}

@ApiTags('Models')
@Controller('models')
@UseGuards(JwtAuthGuard, RolesGuard, ResearchWorkspaceGuard)
@ApiCookieAuth()
export class ModelsController {
  constructor(private readonly modelsService: ModelsService) {}

  @Get()
  @Roles(UserRole.RESEARCHER, UserRole.ADMIN)
  @ApiOperation({ summary: 'List trained models' })
  @ApiQuery({ name: 'page', required: false })
  @ApiQuery({ name: 'limit', required: false })
  @ApiQuery({ name: 'status', required: false, enum: ModelStatus })
  async findAll(
    @Query('page') page?: number,
    @Query('limit') limit?: number,
    @Query('status') status?: ModelStatus,
    @Req() req?: Request,
  ) {
    return this.modelsService.findAll({ page, limit, status }, req!.user as any);
  }

  @Get(':id')
  @Roles(UserRole.RESEARCHER, UserRole.ADMIN)
  @ApiOperation({ summary: 'Get model details' })
  async findOne(@Param('id', ParseUUIDPipe) id: string, @Req() req: Request) {
    return this.modelsService.findOne(id, req.user as any);
  }

  @Post('sync')
  @Roles(UserRole.ADMIN)
  @ApiOperation({ summary: 'Sync models from ML service (admin only)' })
  async sync() {
    return this.modelsService.syncFromMlService();
  }

  @Post(':id/activate')
  @Roles(UserRole.ADMIN)
  @ApiOperation({ summary: 'Make this model serve patient predictions' })
  async activate(@Param('id', ParseUUIDPipe) id: string, @Body() dto: ApproveModelDto, @Req() req: Request) {
    return this.modelsService.activate(id, (req.user as any).id, dto.reason);
  }

  @Post(':id/release')
  @Roles(UserRole.ADMIN)
  @ApiOperation({ summary: 'Offer this model as a choice on the assessment form, or withdraw it' })
  async release(@Param('id', ParseUUIDPipe) id: string, @Body() dto: ReleaseModelDto, @Req() req: Request) {
    return this.modelsService.setReleased(id, (req.user as any).id, dto.released, dto.reason);
  }
}
